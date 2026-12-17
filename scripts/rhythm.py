"""5 ms spectral novelty, global pulse estimation and beat-synchronous features."""
from dataclasses import dataclass
import numpy as np
from scipy import ndimage, signal, fft
from source import run, MAX_SECONDS

STEP = 5
RATE = 16000
HOP = STEP * RATE // 1000


@dataclass
class Analysis:
    duration: float
    onset: np.ndarray
    bass: np.ndarray
    energy: np.ndarray


def scaled(values, percentile=97):
    return np.clip(values / max(1e-8, np.percentile(values, percentile)), 0, 1.5)


def analyze(path):
    raw = run(['ffmpeg','-nostdin','-v','error','-protocol_whitelist','file,pipe','-i',str(path),
               '-t',str(MAX_SECONDS + 1),'-map','0:a:0','-ac','1','-ar',str(RATE),'-f','f32le','-'])
    samples = np.frombuffer(raw, '<f4')
    if not 6*RATE <= len(samples) <= MAX_SECONDS*RATE:
        raise ValueError('Choose audio between 6 seconds and 30 minutes long.')
    peak = np.max(np.abs(samples))
    if not np.isfinite(peak) or peak < 0.00005:
        raise ValueError('Audio is silent or invalid.')
    frames = np.lib.stride_tricks.sliding_window_view(
        np.pad(samples/peak, 320), 640)[::HOP]
    energy = np.sqrt(np.mean(frames[:,::8]**2, axis=1))
    window = np.hanning(640).astype('f')
    flux = []
    prev = np.zeros((2,321),dtype='f')
    for start in range(0,len(frames),2048):
        spec = np.abs(fft.rfft(frames[start:start+2048]*window))
        spec = np.vstack([prev, np.log1p(5*spec)])
        prev = spec[-2:]
        delta = np.maximum(0, spec[2:] - spec[:-2])
        flux.append(np.stack([delta[:,:9].mean(1),delta[:,9:70].mean(1),delta[:,70:].mean(1)]))
    bands = np.hstack(flux)
    bands = np.stack([scaled(b) for b in bands])
    novelty = np.average(bands, weights=[.25,.4,.35],axis=0)
    novelty = np.maximum(0, novelty - .8*ndimage.uniform_filter1d(novelty, 25))
    onset = scaled(ndimage.gaussian_filter1d(novelty, 1.25))
    if onset.max() < .05 or np.count_nonzero(onset > .2) < 10:
        raise ValueError('No rhythmic accents detected.')
    return Analysis(len(samples)*1000/RATE, onset, bands[0], scaled(ndimage.gaussian_filter1d(energy,10)))


def phase_score(indices, weights, period):
    # Pool onset peaks modulo a beat. The narrow kernel penalizes cumulative drift.
    n = round(period)
    hist = np.bincount(np.rint(indices % period).astype(int) % n, weights, minlength=n)
    smooth = ndimage.gaussian_filter1d(hist, 2.7, mode='wrap')
    return smooth.max() / (hist.sum()/n), int(smooth.argmax())


def estimate(a, bpm=None, offset=None):
    f = a.onset
    peaks = signal.find_peaks(f, distance=9, height=.15)[0]
    if len(peaks) < 6:
        raise ValueError('Too few accents to estimate the tempo reliably.')
    w = f[peaks] * (1+.4*a.bass[peaks])
    if bpm is None:
        x = f - np.mean(f)
        corr = signal.correlate(x,x,method='fft')[len(x)-1:]
        corr /= max(1e-9, corr[0])
        candidates = np.arange(72,200.01,.1)
        periods = 60000/STEP/candidates
        score = sum(np.interp(periods*k,np.arange(len(corr)),corr,right=0)*gain
                    for k,gain in [(1,1),(2,.75),(3,.45),(4,.55),(8,.25),(.5,.2)])
        score *= np.exp(-.35*np.log2(candidates/124)**2)
        top = signal.find_peaks(score,distance=25)[0].tolist() + [np.argmax(score)]
        best = (-1e6,0)
        for i in sorted(set(top), key=lambda j:-score[j])[:6]:
            for b in np.arange(candidates[i]-.8,candidates[i]+.81,.05):
                strength, _ = phase_score(peaks,w,60000/STEP/b)
                quality = score[i] + .17*np.log(strength)
                if quality > best[0]:
                    best = (quality,b)
        b = best[1]
        fine = np.arange(b-.06,b+.061,.005)
        bpm = max(fine,key=lambda v:phase_score(peaks,w,60000/STEP/v)[0])
        # A regular fast pulse with strong alternating accents can look like half tempo.
        if bpm <= 100:
            double_period = 30000/STEP/bpm
            _, phase = phase_score(peaks,w,double_period)
            deviation = (peaks-phase+double_period/2)%double_period-double_period/2
            if w[abs(deviation)<5].sum() > .65*w.sum():
                bpm *= 2
        if abs(bpm-round(bpm)) < .045 and abs(bpm-round(bpm))*a.duration/bpm < 50:
            bpm = round(bpm)
        bpm = round(bpm,3)
    beat = 60000/bpm
    strength, phase = phase_score(peaks,w,beat/STEP)
    # Refine the offset from nearby attacks. Energy rises slightly before the transient.
    if offset is None:
        diffs = (peaks*STEP - phase*STEP + beat/2) % beat - beat/2
        close = abs(diffs) < 24
        shift = np.average(diffs[close],weights=w[close]) if close.any() else 0
        offset = round((phase*STEP + shift + 4) % beat)
        times = np.arange(offset, a.duration, beat)
        idx = np.clip(np.rint(times/STEP).astype(int),0,len(f)-1)
        weight = f[idx] + a.bass[idx] + a.energy[idx]
        bar = np.argmax([np.mean(weight[k::4]) if len(weight)>k else 0 for k in range(4)])
        if bar:
            offset = round(offset+(bar-4)*beat)
    print(f'Pulse strength   {strength:.2f}× mean accent density')
    if strength < 1.65:
        print('Warning          Weak pulse. Check BPM and offset in the editor.')
    return [(offset,beat,4)]


@dataclass
class Tick:
    t: int
    beat: float
    sub: int
    bar: int
    hit: float
    bass: float
    energy: float
    loud: bool = False


def grid(a,timing):
    attack = ndimage.maximum_filter1d(a.onset,9)
    bass = ndimage.maximum_filter1d(a.bass,9)
    power = ndimage.uniform_filter1d(a.energy,80)
    ticks = []
    bar0 = 0
    for i,(start,beat,meter) in enumerate(timing):
        stop = min(a.duration, timing[i+1][0]) if i+1<len(timing) else a.duration
        for k,t in enumerate(np.arange(start,stop,beat/4)):
            if t < 0 or t >= stop-1:
                continue
            idx = min(len(attack)-1,round(t/STEP))
            bar = bar0+k//(4*meter)
            ticks.append(Tick(round(t),beat,k%(4*meter),bar,float(attack[idx]),
                              float(bass[idx]),float(power[idx])))
        if ticks:
            bar0 = ticks[-1].bar+1
    if not ticks:
        raise ValueError("No timing points within the song.")
    # Use four-bar phrases to avoid rapid changes of kiai or density.
    phrases = np.array([t.bar//4 for t in ticks])
    values = np.array([t.energy+.33*t.hit for t in ticks])
    levels = np.bincount(phrases,values)/np.maximum(1,np.bincount(phrases))
    threshold = max(.45,np.percentile(levels,72))
    for tick in ticks:
        tick.loud = bool(levels[tick.bar//4] >= threshold)
    return ticks
