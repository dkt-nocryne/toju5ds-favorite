//! egui frontend. Drawing only: screen state lives in `model`, decisions in `core`.
#![cfg_attr(not(test), windows_subsystem = "windows")]

use eframe::egui::{self, Color32, CornerRadius, Sense, Stroke, StrokeKind, TextureHandle, TextureOptions, Vec2};
use std::collections::HashMap;
use std::path::{Path, PathBuf};
use std::sync::mpsc::{channel, Receiver};
use std::time::Duration;
use toju5ds_fav::connection::GameConnection;
use toju5ds_fav::core::{Engine, MAX_STAGE, MIN_STAGE, RACES};
use toju5ds_fav::model::AppModel;
use toju5ds_fav::passwords::PASSWORDS;
use toju5ds_fav::updater::{self, Release, UreqHttp};
use toju5ds_fav::{alerts, app_version, assets};

const WIDTH: f32 = 540.0;
const HEIGHT: f32 = 405.0;
const PASSWORD_SIZE: [f32; 2] = [560.0, 480.0];
const CARD: f32 = 96.0;
const CARD_GAP: f32 = 4.0;
const UPCOMING_GAP: f32 = CARD_GAP;
const RACE_COMBO: f32 = 120.0;
const SMALL: f32 = 32.0;
const RED: Color32 = Color32::from_rgb(255, 0, 0);
const GREEN: Color32 = Color32::from_rgb(22, 163, 74);
const GREY: Color32 = Color32::from_rgb(100, 116, 139);

fn main() {
    let args: Vec<String> = std::env::args().collect();
    if args.iter().any(|a| a == "--self-test") {
        std::process::exit(self_test());
    }
    updater::cleanup_after_update(&args);
    let title = format!("闘獣王5d's FAVツール{}", app_version());
    let mut viewport = egui::ViewportBuilder::default()
        .with_title(&title)
        .with_inner_size([WIDTH, HEIGHT])
        .with_resizable(false)
        .with_maximize_button(false);
    if let Some(icon) = app_icon() {
        viewport = viewport.with_icon(icon);
    }
    let options = eframe::NativeOptions { viewport, ..Default::default() };
    let result = eframe::run_native(&title, options, Box::new(|cc| {
        install_japanese_font(&cc.egui_ctx);
        cc.egui_ctx.set_theme(egui::ThemePreference::Light);
        let engine = Engine::new().map_err(|e| e.0)?;
        Ok(Box::new(FavApp::new(&cc.egui_ctx, engine)))
    }));
    if let Err(error) = result {
        show_fatal(&error.to_string());
    }
}

fn app_icon() -> Option<egui::IconData> {
    let icon = image::load_from_memory(assets::APP_PNG).ok()?.to_rgba8();
    Some(egui::IconData { width: icon.width(), height: icon.height(), rgba: icon.into_raw() })
}

/// Data and image check without opening a window (used after building the exe).
fn self_test() -> i32 {
    let Ok(engine) = Engine::new() else { return 1 };
    if assets::IMAGES.iter().any(|(_, bytes)| image::load_from_memory(bytes).is_err()) {
        return 2;
    }
    let mut model = AppModel::new(engine);
    for stage in [1, 2, 10, 11, 20, 21, 23, 29, 30] {
        for (race, _) in RACES {
            model.set_left(race);
            model.set_right("精霊");
            model.set_stage(stage);
            if model.cards.iter().any(|c| c.monster.as_ref().is_some_and(|m| model.engine.image_file(m).is_none())) {
                return 3;
            }
        }
    }
    0
}

#[cfg(windows)]
fn show_fatal(message: &str) {
    use windows_sys::Win32::UI::WindowsAndMessaging::{MessageBoxW, MB_ICONERROR};
    let wide = |s: &str| s.encode_utf16().chain([0]).collect::<Vec<u16>>();
    // SAFETY: null-terminated UTF-16 strings that outlive the call.
    unsafe { MessageBoxW(std::ptr::null_mut(), wide(message).as_ptr(), wide("起動できません").as_ptr(), MB_ICONERROR) };
}

#[cfg(not(windows))]
fn show_fatal(message: &str) {
    eprintln!("起動できません: {message}");
}

/// egui's bundled fonts have no Japanese glyphs: use an installed Windows font.
fn install_japanese_font(ctx: &egui::Context) {
    let dir = PathBuf::from(std::env::var_os("WINDIR").unwrap_or("C:\\Windows".into())).join("Fonts");
    let Some(bytes) = ["YuGothM.ttc", "meiryo.ttc", "msgothic.ttc"].iter().find_map(|f| std::fs::read(dir.join(f)).ok())
    else { return };
    let mut fonts = egui::FontDefinitions::default();
    fonts.font_data.insert("jp".into(), egui::FontData::from_owned(bytes).into());
    for family in [egui::FontFamily::Proportional, egui::FontFamily::Monospace] {
        fonts.families.entry(family).or_default().insert(0, "jp".into());
    }
    ctx.set_fonts(fonts);
}

enum UpdateMsg {
    Checked(Option<Release>),
    Progress(u64, u64),
    Downloaded(PathBuf),
    Failed(String),
}

enum Dialog {
    None,
    Error(String, String),
    Offer(Release),
    Downloading(String, f32),
    Restart(PathBuf),
}

struct FavApp {
    model: AppModel,
    connection: GameConnection,
    textures: HashMap<String, TextureHandle>,
    blank: TextureHandle,
    expanded: bool,
    pid: Option<u32>,
    picker_open: bool,
    processes: Result<Vec<(u32, String)>, String>,
    passwords_open: bool,
    password_feedback: String,
    updates: Option<Receiver<UpdateMsg>>,
    dialog: Dialog,
    window_size: Option<Vec2>,
    password_size: Option<Vec2>,
}

impl FavApp {
    fn new(ctx: &egui::Context, engine: Engine) -> Self {
        let mut textures = HashMap::new();
        for name in engine.monster_names().map(str::to_owned).collect::<Vec<_>>() {
            if let Some(texture) = engine.image_file(&name).and_then(assets::image).and_then(|b| load_texture(ctx, &name, b)) {
                textures.insert(name, texture);
            }
        }
        let blank = assets::image("none.png").and_then(|b| load_texture(ctx, "none", b))
            .unwrap_or_else(|| ctx.load_texture("none", egui::ColorImage::filled([32, 32], Color32::TRANSPARENT), TextureOptions::NEAREST));
        let mut app = Self {
            model: AppModel::new(engine),
            connection: GameConnection::default(),
            textures,
            blank,
            expanded: false,
            pid: None,
            picker_open: false,
            processes: Ok(Vec::new()),
            passwords_open: false,
            password_feedback: "ゲーム起動後、その都度パスワードを入力してください。".into(),
            updates: None,
            dialog: Dialog::None,
            window_size: None,
            password_size: None,
        };
        app.start_update_check(ctx);
        app
    }

    /// Only a released exe (5ds_FAV.exe or 5ds_FAV_<version>.exe) checks; development builds never do.
    fn start_update_check(&mut self, ctx: &egui::Context) {
        let Some(exe) = updater::running_exe() else { return };
        if !exe.file_name().and_then(|n| n.to_str()).is_some_and(updater::is_release_name) {
            return;
        }
        let (sender, receiver) = channel();
        let ctx = ctx.clone();
        std::thread::spawn(move || {
            let release = updater::fetch_latest(&UreqHttp, &app_version()).ok().flatten();
            let _ = sender.send(UpdateMsg::Checked(release));
            ctx.request_repaint();
        });
        self.updates = Some(receiver);
    }

    fn start_download(&mut self, ctx: &egui::Context, release: Release) {
        let Some(folder) = updater::running_exe().and_then(|p| p.parent().map(PathBuf::from)) else { return };
        let (sender, receiver) = channel();
        let ctx = ctx.clone();
        self.dialog = Dialog::Downloading(release.version.clone(), 0.0);
        std::thread::spawn(move || {
            let progress_sender = sender.clone();
            let progress_ctx = ctx.clone();
            let result = updater::download(&UreqHttp, &release, &folder, |done, total| {
                let _ = progress_sender.send(UpdateMsg::Progress(done, total));
                progress_ctx.request_repaint();
            });
            let _ = sender.send(match result {
                Ok(path) => UpdateMsg::Downloaded(path),
                Err(error) => UpdateMsg::Failed(error),
            });
            ctx.request_repaint();
        });
        self.updates = Some(receiver);
    }

    fn poll(&mut self) {
        for event in self.connection.drain() {
            self.model.handle_event(event);
        }
        let messages: Vec<UpdateMsg> = self.updates.as_ref().map(|r| r.try_iter().collect()).unwrap_or_default();
        for message in messages {
            self.dialog = match (message, std::mem::replace(&mut self.dialog, Dialog::None)) {
                (UpdateMsg::Checked(Some(release)), Dialog::None) => Dialog::Offer(release),
                (UpdateMsg::Checked(_), dialog) => dialog,
                (UpdateMsg::Progress(done, total), Dialog::Downloading(version, _)) =>
                    Dialog::Downloading(version, done as f32 / total.max(1) as f32),
                (UpdateMsg::Progress(..), dialog) => dialog,
                (UpdateMsg::Downloaded(path), _) => Dialog::Restart(path),
                (UpdateMsg::Failed(error), _) => Dialog::Error("アップデートできません".into(), error),
            };
        }
        while self.model.sound_requests > 0 {
            self.model.sound_requests -= 1;
            self.play_sound();
        }
    }

    fn play_sound(&mut self) {
        if let Err(error) = alerts::play_alert_sound() {
            self.dialog = Dialog::Error("通知音を再生できません".into(), error);
        }
    }

    fn connect(&mut self) {
        let Some(pid) = self.pid else {
            self.open_picker();
            return;
        };
        #[cfg(windows)]
        self.connection.connect(pid);
        #[cfg(not(windows))]
        let _ = pid;
        self.model.begin_auto(self.connection.generation);
    }

    fn disconnect(&mut self) {
        self.connection.disconnect();
        self.model.end_auto(self.connection.generation);
    }

    fn open_picker(&mut self) {
        self.picker_open = true;
        self.reload_processes();
    }

    fn reload_processes(&mut self) {
        #[cfg(windows)]
        {
            self.processes = toju5ds_fav::memory::game_processes().map_err(|e| e.0);
        }
    }

    fn texture(&self, monster: Option<&str>) -> &TextureHandle {
        monster.and_then(|m| self.textures.get(m)).unwrap_or(&self.blank)
    }
}

fn load_texture(ctx: &egui::Context, name: &str, bytes: &[u8]) -> Option<TextureHandle> {
    let image = image::load_from_memory(bytes).ok()?.to_rgba8();
    let size = [image.width() as usize, image.height() as usize];
    let color = egui::ColorImage::from_rgba_unmultiplied(size, image.as_raw());
    Some(ctx.load_texture(name, color, TextureOptions::NEAREST))
}

/// Toggle switch: grey with the knob left when off, green with the knob right when on.
fn toggle(ui: &mut egui::Ui, on: bool) -> egui::Response {
    let size = Vec2::new(44.0, 24.0);
    let (rect, response) = ui.allocate_exact_size(size, Sense::click());
    if ui.is_rect_visible(rect) {
        let t = ui.ctx().animate_bool_responsive(response.id, on);
        let color = if on { GREEN } else { GREY };
        ui.painter().rect_filled(rect, CornerRadius::same(12), color);
        let x = egui::lerp(rect.left() + 12.0..=rect.right() - 12.0, t);
        ui.painter().circle_filled(egui::pos2(x, rect.center().y), 8.0, Color32::WHITE);
    }
    response
}

fn combo<T: Clone + PartialEq>(ui: &mut egui::Ui, id: &str, width: f32, current: &str, enabled: bool,
                               values: impl IntoIterator<Item = (T, String)>) -> Option<T> {
    let mut chosen = None;
    ui.add_enabled_ui(enabled, |ui| {
        egui::ComboBox::from_id_salt(id).width(width).selected_text(current).height(400.0).show_ui(ui, |ui| {
            for (value, label) in values {
                if ui.selectable_label(label == current, label).clicked() {
                    chosen = Some(value);
                }
            }
        });
    });
    chosen
}

impl eframe::App for FavApp {
    fn ui(&mut self, ui: &mut egui::Ui, _frame: &mut eframe::Frame) {
        let ctx = ui.ctx().clone();
        self.poll();
        if self.model.auto_enabled || self.updates.is_some() {
            ctx.request_repaint_after(Duration::from_millis(100));
        }
        let margin = 8.0;
        let frame = egui::Frame::central_panel(ui.style()).inner_margin(margin);
        let content = egui::CentralPanel::default().frame(frame).show(ui, |ui| {
            // Rows with a natural width decide the window width; full-width rows
            // (separators, right-aligned buttons, wrapped text) follow it.
            let mut width = self.controls(ui);
            ui.add_space(6.0);
            width = width.max(self.cards(ui));
            ui.add_space(6.0);
            width = width.max(self.upcoming(ui));
            ui.add_space(6.0);
            self.footer(ui);
            if self.expanded {
                ui.separator();
                self.connection_panel(ui);
            }
            // The panel's own rect fills the window; the cursor marks the real content end.
            Vec2::new(width, ui.cursor().min.y - ui.max_rect().min.y - ui.spacing().item_spacing.y)
        }).inner;
        self.fit_window(&ctx, content + Vec2::splat(margin * 2.0));
        self.picker_window(&ctx);
        self.password_window(&ctx);
        self.dialogs(&ctx);
    }
}

impl FavApp {
    /// Shrink or grow the fixed-size window to exactly fit the content.
    fn fit_window(&mut self, ctx: &egui::Context, size: Vec2) {
        let size = size.ceil();
        if self.window_size != Some(size) {
            self.window_size = Some(size);
            ctx.send_viewport_cmd(egui::ViewportCommand::InnerSize(size));
        }
    }

    /// Returns the natural width of the two control rows.
    fn controls(&mut self, ui: &mut egui::Ui) -> f32 {
        let manual = !self.model.auto_enabled;
        // Two compact lines: left race + stage, right race + arrows.
        let races = || RACES.iter().map(|(r, _)| (*r, r.to_string()));
        let first = egui::Grid::new("races").num_columns(4).spacing([6.0, 4.0]).show(ui, |ui| {
            ui.label("左F");
            if let Some(race) = combo(ui, "left", RACE_COMBO, self.model.left, manual, races()) {
                self.model.set_left(race);
            }
            ui.label("ステージ");
            let stages = (MIN_STAGE..=MAX_STAGE).map(|s| (s, s.to_string()));
            if let Some(stage) = combo(ui, "stage", 56.0, &self.model.stage.to_string(), manual, stages) {
                self.model.set_stage(stage);
            }
            ui.end_row();
            ui.label("右F");
            if let Some(race) = combo(ui, "right", RACE_COMBO, self.model.right, manual, races()) {
                self.model.set_right(race);
            }
            ui.label("");
            ui.horizontal(|ui| {
                if ui.add_enabled(self.model.can_move(-1), egui::Button::new("←")).clicked() {
                    self.model.move_stage(-1);
                }
                if ui.add_enabled(self.model.can_move(1), egui::Button::new("→")).clicked() {
                    self.model.move_stage(1);
                }
            });
            ui.end_row();
        });
        ui.separator();
        let second = ui.horizontal(|ui| {
            ui.label("アラート");
            let choices = self.model.alert_choices.clone().into_iter().map(|m| (m.clone(), m));
            let current = self.model.alert_monster.clone();
            if let Some(monster) = combo(ui, "alert", 150.0, &current, true, choices) {
                self.model.select_alert(monster);
            }
            if toggle(ui, self.model.alert_enabled).on_hover_text("自分の手番で選んだモンスターが出る時に鳴らす").clicked() {
                self.model.toggle_alert();
            }
            ui.label(if self.model.alert_enabled { "ON" } else { "OFF" });
            if ui.button("テスト再生").clicked() {
                self.play_sound();
            }
        });
        first.response.rect.width().max(second.response.rect.width())
    }

    /// Returns the natural width of the four cards.
    fn cards(&self, ui: &mut egui::Ui) -> f32 {
        // Adjacent cards, centred as a block when a control row is wider.
        let total = CARD * 4.0 + CARD_GAP * 3.0;
        ui.horizontal(|ui| {
            ui.spacing_mut().item_spacing.x = CARD_GAP;
            let offset = ((ui.available_width() - total) / 2.0).floor();
            if offset > 0.0 {
                ui.add_space(offset - CARD_GAP);
            }
            for card in &self.model.cards {
                ui.allocate_ui_with_layout(Vec2::new(CARD, CARD + 24.0),
                                           egui::Layout::top_down(egui::Align::Center), |ui| {
                    ui.label(if card.label.is_empty() { " " } else { &card.label });
                    let image = egui::Image::new((self.texture(card.monster.as_deref()).id(), Vec2::splat(CARD)));
                    let response = ui.add(image);
                    if card.current {
                        ui.painter().rect_stroke(response.rect, CornerRadius::ZERO,
                                                 Stroke::new(8.0, RED), StrokeKind::Inside);
                    }
                    if let Some(monster) = &card.monster {
                        response.on_hover_text(monster);
                    }
                });
            }
        });
        total
    }

    /// Returns the natural width of the 4x2 list.
    fn upcoming(&self, ui: &mut egui::Ui) -> f32 {
        egui::Grid::new("upcoming").num_columns(4).spacing([UPCOMING_GAP, 2.0]).show(ui, |ui| {
            for index in 0..8 {
                ui.vertical(|ui| {
                    ui.set_width(SMALL * 3.0);
                    match self.model.upcoming.get(index) {
                        Some(prediction) => {
                            ui.label(format!("STAGE {}", prediction.stage));
                            ui.horizontal(|ui| {
                                ui.spacing_mut().item_spacing.x = 0.0;
                                for monster in &prediction.monsters {
                                    ui.add(egui::Image::new((self.texture(Some(monster)).id(), Vec2::splat(SMALL))))
                                        .on_hover_text(monster);
                                }
                            });
                        }
                        None => {
                            ui.label(" ");
                            ui.add_space(SMALL);
                        }
                    }
                });
                if index % 4 == 3 {
                    ui.end_row();
                }
            }
        }).response.rect.width()
    }

    fn footer(&mut self, ui: &mut egui::Ui) {
        ui.horizontal(|ui| {
            let label = if self.expanded { "自動取得 ▲" } else { "自動取得 ▼" };
            if ui.button(label).clicked() {
                self.expanded = !self.expanded;
            }
            ui.label(&self.model.status_short);
            ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                if ui.button("隠しパスワード").clicked() {
                    self.passwords_open = true;
                }
            });
        });
    }

    fn connection_panel(&mut self, ui: &mut egui::Ui) {
        ui.horizontal(|ui| {
            ui.label("PID");
            ui.label(self.pid.map_or("未選択".to_owned(), |p| p.to_string()));
            if ui.button("プロセスを選択").clicked() {
                self.open_picker();
            }
            ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                if ui.button("再接続").clicked() {
                    self.connect();
                }
            });
        });
        ui.horizontal(|ui| {
            ui.label("表示するプレイヤー");
            let current = self.model.target_rank.map_or("自分".to_owned(), |r| format!("プレイヤー{r}"));
            let targets = std::iter::once((None, "自分".to_owned()))
                .chain((1..=4).map(|r| (Some(r), format!("プレイヤー{r}"))));
            if let Some(rank) = combo(ui, "target", 110.0, &current, true, targets) {
                self.model.set_target(rank);
            }
        });
        ui.add_space(4.0);
        ui.label(&self.model.connection_message);
        ui.add_space(4.0);
        ui.horizontal(|ui| {
            ui.small("読み取り専用 · ヘルモードの4人プレイ");
            ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                if ui.button("手動に戻す").clicked() {
                    self.disconnect();
                }
            });
        });
    }

    fn picker_window(&mut self, ctx: &egui::Context) {
        if !self.picker_open {
            return;
        }
        let mut open = true;
        let mut chosen = None;
        let mut reload = false;
        egui::Window::new("闘獣王のプロセスを選択").open(&mut open).collapsible(false).resizable(false)
            .default_width(320.0).show(ctx, |ui| {
                ui.label("「闘獣王」を含むプロセスだけを表示します。");
                match &self.processes {
                    Err(error) => { ui.label(error); }
                    Ok(list) if list.is_empty() => { ui.label("ゲームを起動して「更新」を押してください。"); }
                    Ok(list) => {
                        for (pid, name) in list {
                            if ui.button(format!("PID {pid}  {name}")).clicked() {
                                chosen = Some(*pid);
                            }
                        }
                    }
                }
                ui.separator();
                reload = ui.button("更新").clicked();
            });
        if reload {
            self.reload_processes();
        }
        if let Some(pid) = chosen {
            self.pid = Some(pid);
            open = false;
            self.connect();
        }
        self.picker_open &= open;
    }

    /// The password list opens in its own small OS window, sized to its content.
    fn password_window(&mut self, ctx: &egui::Context) {
        if !self.passwords_open {
            return;
        }
        let mut builder = egui::ViewportBuilder::default()
            .with_title("隠しパスワード")
            .with_inner_size(PASSWORD_SIZE)
            .with_resizable(false)
            .with_maximize_button(false)
            .with_minimize_button(false);
        if let Some(icon) = app_icon() {
            builder = builder.with_icon(icon);
        }
        ctx.show_viewport_immediate(egui::ViewportId::from_hash_of("passwords"), builder, |ui, _| {
            let margin = 10.0;
            let frame = egui::Frame::central_panel(ui.style()).inner_margin(margin);
            let size = egui::CentralPanel::default().frame(frame).show(ui, |ui| {
                ui.label("行をクリックするとパスワードだけをコピーします。");
                let grid = egui::Grid::new("passwords").num_columns(3).striped(true).spacing([16.0, 6.0]).show(ui, |ui| {
                    ui.strong("パスワード");
                    ui.strong("モンスター");
                    ui.strong("合成方法");
                    ui.end_row();
                    for entry in &PASSWORDS {
                        let clicked = [entry.password, entry.monster, entry.recipe].iter()
                            .map(|text| ui.add(egui::Label::new(*text).sense(Sense::click())).clicked())
                            .fold(false, |any, c| any | c);
                        ui.end_row();
                        if clicked {
                            ui.ctx().copy_text(entry.password.to_owned());
                            self.password_feedback = format!("コピーしました: {}", entry.password);
                        }
                    }
                });
                ui.separator();
                ui.label(&self.password_feedback);
                Vec2::new(grid.response.rect.width(),
                          ui.cursor().min.y - ui.max_rect().min.y - ui.spacing().item_spacing.y)
            }).inner;
            let size = (size + Vec2::splat(margin * 2.0)).ceil();
            if self.password_size != Some(size) {
                self.password_size = Some(size);
                ui.ctx().send_viewport_cmd(egui::ViewportCommand::InnerSize(size));
            }
            if ui.ctx().input(|i| i.viewport().close_requested()) {
                self.passwords_open = false;
            }
        });
    }

    /// Swap the download in as 5ds_FAV.exe and start it; put everything back on failure.
    fn restart_with(&self, downloaded: &Path) -> Result<(), String> {
        let running = updater::running_exe().ok_or("実行中のExeを確認できません")?;
        let manual = format!("{} を直接起動してください。", downloaded.display());
        let (installed, old) = updater::install(downloaded, &running)
            .map_err(|e| format!("{e}\n{manual}"))?;
        updater::launch_replacement(&installed, &old).map_err(|_| {
            updater::rollback(downloaded, &running, &installed, &old);
            format!("新しいバージョンを起動できません。\n{manual}")
        })
    }

    fn dialogs(&mut self, ctx: &egui::Context) {
        let mut next = None;
        let mut restarting = false;
        match &self.dialog {
            Dialog::None => {}
            Dialog::Error(title, message) => {
                egui::Modal::new(egui::Id::unique("error")).show(ctx, |ui| {
                    ui.heading(title);
                    ui.label(message);
                    if ui.button("閉じる").clicked() {
                        next = Some(Dialog::None);
                    }
                });
            }
            Dialog::Offer(release) => {
                egui::Modal::new(egui::Id::unique("offer")).show(ctx, |ui| {
                    ui.set_max_width(380.0);
                    ui.heading("アップデートの確認");
                    ui.label(format!("新しいバージョン {} があります（現在 {}）。", release.version, app_version()));
                    if !release.notes.is_empty() {
                        let notes: String = release.notes.chars().take(600).collect();
                        egui::ScrollArea::vertical().max_height(160.0).show(ui, |ui| ui.label(notes));
                    }
                    ui.label("今すぐアップデートしますか？ 更新後、自動で再起動します。");
                    ui.horizontal(|ui| {
                        if ui.button("アップデート").clicked() {
                            next = Some(Dialog::Offer(release.clone()));
                        }
                        if ui.button("後で").clicked() {
                            next = Some(Dialog::None);
                        }
                    });
                });
                if let Some(Dialog::Offer(release)) = next.take() {
                    self.start_download(ctx, release);
                    return;
                }
            }
            Dialog::Downloading(version, fraction) => {
                egui::Modal::new(egui::Id::unique("download")).show(ctx, |ui| {
                    ui.label(format!("バージョン {version} を取得しています"));
                    ui.add(egui::ProgressBar::new(*fraction).show_percentage().desired_width(280.0));
                });
            }
            Dialog::Restart(path) => {
                egui::Modal::new(egui::Id::unique("restart")).show(ctx, |ui| {
                    ui.label("ダウンロードが完了しました。新しいバージョンで再起動します。");
                    if ui.button("OK").clicked() {
                        next = Some(match self.restart_with(path) {
                            Ok(()) => {
                                restarting = true;
                                Dialog::None
                            }
                            Err(message) => Dialog::Error("アップデートできません".into(), message),
                        });
                    }
                });
            }
        }
        if restarting {
            self.connection.disconnect();
            ctx.send_viewport_cmd(egui::ViewportCommand::Close);
        }
        if let Some(dialog) = next {
            self.dialog = dialog;
        }
    }
}
