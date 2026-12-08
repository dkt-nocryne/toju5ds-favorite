//! Background polling (port of connection.py): the worker only sends messages.
use crate::core::{FavError, GameState};
use crate::memory::{GameReader, ProcessMemory};
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::mpsc::{channel, Receiver, Sender};
use std::sync::Arc;
use std::time::Duration;

#[derive(Debug, Clone, PartialEq)]
pub enum Event {
    Status(String),
    Snapshot(Box<GameState>),
    Error(String),
}

const POLL: Duration = Duration::from_millis(500);
const MAX_FAILURES: u32 = 6;

pub struct GameConnection {
    sender: Sender<(u64, Event)>,
    events: Receiver<(u64, Event)>,
    stop: Arc<AtomicBool>,
    pub generation: u64,
}

impl Default for GameConnection {
    fn default() -> Self {
        let (sender, events) = channel();
        Self { sender, events, stop: Arc::new(AtomicBool::new(false)), generation: 0 }
    }
}

impl GameConnection {
    pub fn disconnect(&mut self) {
        self.stop.store(true, Ordering::Relaxed);
        self.generation += 1;
    }

    /// Start reading `pid` with the real Windows reader.
    #[cfg(windows)]
    pub fn connect(&mut self, pid: u32) {
        self.connect_with(pid, crate::memory::WindowsProcess::open);
    }

    pub fn connect_with<P, F>(&mut self, pid: u32, open: F)
    where
        P: ProcessMemory + Send + 'static,
        F: FnOnce(u32) -> Result<P, FavError> + Send + 'static,
    {
        self.disconnect();
        let stop = Arc::new(AtomicBool::new(false));
        self.stop = stop.clone();
        let (generation, sender) = (self.generation, self.sender.clone());
        std::thread::Builder::new()
            .name("Favorite read-only connection".into())
            .spawn(move || run(generation, &stop, pid, open, &sender))
            .expect("thread");
    }

    /// Pending events of the current connection; stale generations are dropped.
    pub fn drain(&self) -> Vec<Event> {
        self.events.try_iter().filter(|(g, _)| *g == self.generation).map(|(_, e)| e).collect()
    }
}

pub fn run<P, F>(generation: u64, stop: &AtomicBool, pid: u32, open: F, sender: &Sender<(u64, Event)>)
where
    P: ProcessMemory,
    F: FnOnce(u32) -> Result<P, FavError>,
{
    let emit = |event: Event| {
        if !stop.load(Ordering::Relaxed) {
            let _ = sender.send((generation, event));
        }
    };
    if stop.load(Ordering::Relaxed) {
        return;
    }
    emit(Event::Status("ゲームを確認しています…".into()));
    let result = (|| -> Result<(), FavError> {
        let process = open(pid)?;
        emit(Event::Status("ゲームの読み取り位置を確認しています…".into()));
        let mut reader = GameReader::new(process);
        reader.discover(stop)?;
        let mut failures = 0;
        while !stop.load(Ordering::Relaxed) {
            match reader.snapshot() {
                Ok(state) => {
                    failures = 0;
                    emit(Event::Snapshot(Box::new(state)));
                }
                Err(error) => {
                    failures += 1;
                    // Immediately invalidate stale cards. Brief reallocations may recover.
                    emit(Event::Status(error.0.clone()));
                    if failures >= MAX_FAILURES || !reader.process.alive() {
                        return Err(error);
                    }
                }
            }
            std::thread::sleep(POLL);
        }
        Ok(())
    })();
    // The process handle is closed when `reader` is dropped, on every path.
    if let Err(error) = result {
        emit(Event::Error(error.0));
    }
}
