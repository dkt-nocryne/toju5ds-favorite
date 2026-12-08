//! Hidden passwords supplied by the user; clicking a row copies only the password.

pub struct PasswordEntry {
    pub password: &'static str,
    pub monster: &'static str,
    pub recipe: &'static str,
}

pub const PASSWORDS: [PasswordEntry; 12] = [
    PasswordEntry { password: "ipsiroll", monster: "ルビードロップ", recipe: "（メタルスライム＋フェニクス）" },
    PasswordEntry { password: "detominami", monster: "氷巨人", recipe: "（サイクロプス＋ブリザードン）" },
    PasswordEntry { password: "doropanku", monster: "市橋", recipe: "（マジシャン＋スリープデビル）" },
    PasswordEntry { password: "bbaspark", monster: "リザリエル", recipe: "（リザードウォリア＋メタトロン）" },
    PasswordEntry { password: "sattanko", monster: "ザ・ゴールド", recipe: "（壁・ゴルドドラゴン）" },
    PasswordEntry { password: "momotinko", monster: "金グリフォン", recipe: "（グリフォン＋光の精＋光の精）" },
    PasswordEntry { password: "bufftamakin", monster: "銀グリフォン", recipe: "（グリフォン＋メタスラ＋メタスラ）" },
    PasswordEntry { password: "sitk", monster: "ブーンスライム", recipe: "（レッドスライム＋ゾンデット＋ゾンデット）" },
    PasswordEntry { password: "rom_vipvip", monster: "シースライム", recipe: "（レッドスライム＋スライム＋スライム）" },
    PasswordEntry { password: "omake_zako", monster: "機械兵", recipe: "（ゴブリン＋ゴーレム）" },
    PasswordEntry { password: "kagome886", monster: "Sダンサー", recipe: "（ゴーレム＋壁＋スライム）" },
    PasswordEntry { password: "sannitoron", monster: "カオスソード", recipe: "（クルセイダー＋地獄兵）" },
];
