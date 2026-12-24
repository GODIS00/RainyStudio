//! What the PC is playing (WASAPI loopback) as 16 bands, the bass and the loudness.
//! The microphone is never opened.
use std::f32::consts::TAU;
use std::thread::sleep;
use std::time::{Duration, Instant};

use windows::Win32::Media::Audio::{
    AUDCLNT_BUFFERFLAGS_SILENT, AUDCLNT_SHAREMODE_SHARED, AUDCLNT_STREAMFLAGS_AUTOCONVERTPCM,
    AUDCLNT_STREAMFLAGS_LOOPBACK, AUDCLNT_STREAMFLAGS_SRC_DEFAULT_QUALITY, IAudioCaptureClient, IAudioClient,
    IMMDeviceEnumerator, MMDeviceEnumerator, WAVEFORMATEX, eConsole, eRender,
};
use windows::Win32::System::Com::{
    CLSCTX_ALL, COINIT_MULTITHREADED, CoCreateInstance, CoInitializeEx, CoTaskMemFree, CoUninitialize,
};
use windows::core::Result;

use crate::pc::Senses;

const BANDS: usize = 16;
pub const OUT: usize = BANDS + 2;
const RATE: u32 = 48000;
const SIZE: usize = 2048;
const STEP: Duration = Duration::from_millis(33);

struct Ear {
    last: Vec<f32>,
    window: Vec<f32>,
    /// First and last line of the spectrum for every band, and its weight
    spans: Vec<(usize, usize, f32)>,
    /// The loudest of late: the bands, the bass, the loudness
    peak: [f32; 3],
}

impl Ear {
    fn new() -> Self {
        let edge = |n: usize| 40.0 * 400f32.powf(n as f32 / BANDS as f32); // 40 Hz .. 16 kHz
        let line = |f: f32| (f * SIZE as f32 / RATE as f32).ceil() as usize;
        let spans = (0..BANDS).map(|n| {
            let (lo, hi) = (edge(n), edge(n + 1));
            (line(lo), line(hi).max(line(lo) + 1), ((lo * hi).sqrt() / 1000.0).sqrt())
        });
        Self {
            last: vec![0.0; SIZE],
            window: (0..SIZE).map(|n| 0.5 - 0.5 * (TAU * n as f32 / (SIZE - 1) as f32).cos()).collect(),
            spans: spans.collect(),
            peak: [1e-3; 3],
        }
    }

    fn hear(&mut self, new: &[f32]) -> [f32; OUT] {
        self.last.extend(new);
        self.last.drain(..self.last.len() - SIZE);
        let spectrum = spectrum(self.last.iter().zip(&self.window).map(|(a, b)| a * b).collect());
        let mut out = [0.0; OUT];
        let mut low = 0.0;
        for (n, (from, to, weight)) in self.spans.iter().enumerate() {
            let mean = spectrum[*from..*to].iter().sum::<f32>() / (to - from) as f32;
            out[n] = mean * weight;
            if n < 3 {
                low += mean / 3.0;
            }
        }
        let loud = (new.iter().map(|v| v * v).sum::<f32>() / new.len().max(1) as f32).sqrt();
        let most = out[..BANDS].iter().copied().fold(0.0, f32::max);
        for (peak, (fall, now)) in self.peak.iter_mut().zip([(0.992, most), (0.994, low), (0.994, loud)]) {
            *peak = (*peak * fall).max(now).max(1e-3);
        }
        for band in &mut out[..BANDS] {
            *band = (*band / self.peak[0]).clamp(0.0, 1.0).powf(0.8);
        }
        out[BANDS] = (low / self.peak[1]).powf(1.2).min(1.0);
        out[BANDS + 1] = (loud / self.peak[2]).min(1.0);
        out
    }
}

/// How strong every frequency is (FFT, the size is a power of two).
fn spectrum(samples: Vec<f32>) -> Vec<f32> {
    let n = samples.len();
    let bits = n.trailing_zeros();
    let mut v: Vec<(f32, f32)> =
        (0..n).map(|i| (samples[i.reverse_bits() >> (usize::BITS - bits)], 0.0)).collect();
    let mut half = 1;
    while half < n {
        for k in 0..half {
            let (sin, cos) = (-TAU * k as f32 / (2 * half) as f32).sin_cos();
            for i in (k..n).step_by(2 * half) {
                let (a, b) = (v[i], v[i + half]);
                let t = (b.0 * cos - b.1 * sin, b.0 * sin + b.1 * cos);
                v[i] = (a.0 + t.0, a.1 + t.1);
                v[i + half] = (a.0 - t.0, a.1 - t.1);
            }
        }
        half *= 2;
    }
    v[..=n / 2].iter().map(|(a, b)| a.hypot(*b)).collect()
}

/// The thread: runs while the sound is wanted, starts over when the device changes.
pub fn run(senses: &Senses) {
    // SAFETY: paired with CoUninitialize below, on the same thread, after the last COM object.
    unsafe {
        let ready = CoInitializeEx(None, COINIT_MULTITHREADED).is_ok();
        while senses.stay() {
            if let Err(error) = capture(senses) {
                senses.fail(error.message());
                sleep(Duration::from_millis(500)); // no device, or it was unplugged
            }
        }
        if ready {
            CoUninitialize();
        }
    }
}

/// Returns when nobody listens any more or Windows plays to another device.
///
/// # Safety
/// COM has to be set up in this thread.
unsafe fn capture(senses: &Senses) -> Result<()> {
    unsafe {
        let devices: IMMDeviceEnumerator = CoCreateInstance(&MMDeviceEnumerator, None, CLSCTX_ALL)?;
        let name = || -> Result<Vec<u16>> {
            let id = devices.GetDefaultAudioEndpoint(eRender, eConsole)?.GetId()?;
            let copy = id.as_wide().to_vec();
            CoTaskMemFree(Some(id.0.cast()));
            Ok(copy)
        };
        let ours = name()?;
        let client: IAudioClient = devices.GetDefaultAudioEndpoint(eRender, eConsole)?.Activate(CLSCTX_ALL, None)?;
        let format = WAVEFORMATEX {
            wFormatTag: 3, // 32-bit float
            nChannels: 2,
            nSamplesPerSec: RATE,
            nAvgBytesPerSec: RATE * 8,
            nBlockAlign: 8,
            wBitsPerSample: 32,
            cbSize: 0,
        };
        let flags = AUDCLNT_STREAMFLAGS_LOOPBACK
            | AUDCLNT_STREAMFLAGS_AUTOCONVERTPCM
            | AUDCLNT_STREAMFLAGS_SRC_DEFAULT_QUALITY;
        client.Initialize(AUDCLNT_SHAREMODE_SHARED, flags, 2_000_000, 0, &format, None)?;
        let stream: IAudioCaptureClient = client.GetService()?;
        client.Start()?;
        let (mut ear, mut looked) = (Ear::new(), Instant::now());
        while senses.listening() {
            sleep(STEP);
            let mut new = Vec::new();
            while stream.GetNextPacketSize()? > 0 {
                let (mut data, mut frames, mut state) = (std::ptr::null_mut(), 0, 0);
                stream.GetBuffer(&mut data, &mut frames, &mut state, None, None)?;
                if state & AUDCLNT_BUFFERFLAGS_SILENT.0 as u32 != 0 || data.is_null() {
                    new.resize(new.len() + frames as usize, 0.0);
                } else {
                    let samples = std::slice::from_raw_parts(data.cast::<[f32; 2]>(), frames as usize);
                    new.extend(samples.iter().map(|[left, right]| (left + right) / 2.0));
                }
                stream.ReleaseBuffer(frames)?;
            }
            if new.is_empty() {
                new.resize(RATE as usize / 30, 0.0); // no packets come while nothing plays
            }
            senses.hear(ear.hear(&new).map(|v| (v * 255.0).round() as u8));
            if looked.elapsed() > Duration::from_secs(2) {
                looked = Instant::now();
                if name()? != ours {
                    break;
                }
            }
        }
        client.Stop()
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_tone_lights_its_own_band() {
        for (tone, band) in [(60.0, 1), (440.0, 6), (5000.0, 12)] {
            let mut ear = Ear::new();
            let wave: Vec<f32> = (0..4096).map(|n| 0.3 * (TAU * tone * n as f32 / RATE as f32).sin()).collect();
            let out = ear.hear(&wave);
            let loudest = (0..BANDS).max_by(|a, b| out[*a].total_cmp(&out[*b])).unwrap();
            assert_eq!(loudest, band, "{tone} Hz: {out:?}");
            assert!(out[BANDS + 1] > 0.9);
            for _ in 0..3 {
                assert!(ear.hear(&[0.0; 1600])[BANDS + 1] < 0.01);
            }
        }
    }

    /// cargo test real_sound -- --ignored --nocapture
    #[test]
    #[ignore = "needs a sound device"]
    fn real_sound() {
        let senses = Senses::default();
        senses.listen(true);
        for _ in 0..4 {
            sleep(Duration::from_millis(400));
            println!("{:?}", senses.levels());
        }
        assert!(senses.heard(), "no sound device, or Windows refused");
        senses.listen(false);
    }
}
