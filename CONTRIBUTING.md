# Contributing to OpenChronos-BCI

Thank you for your interest in **OpenChronos-BCI**! This is an open-source neurotechnology research blueprint, and we welcome rigorous, safety-first contributions across acoustics, embedded firmware, DSP, and neurobiology.

> **Note:** All hardware/firmware pull requests must respect the hard safety ceilings defined in [`docs/SAFETY_AND_LIMITS.md`](docs/SAFETY_AND_LIMITS.md) (`I_SPTA <= 720 mW/cm²`, `I_SPPA <= 190 W/cm²`, `MI < 1.9`, hardware Watchdog interlocks).

---

## Who We Are Looking For

### 1. Acoustic & Transducer Engineers (`0.5 MHz` Phased Arrays)
- `k-Wave` / COMSOL / FEM 3D transcranial beam-propagation modeling across varied skull thicknesses (`3.5–9.0 mm`).
- `1–3` piezocomposite / PZT-5A array design, matching-layer optimization, and dry-coupling hydrogel/silicone pad characterization.
- Hydrophone tank calibration protocols.

### 2. Embedded & PCB / Hardware Engineers
- **KiCad** 8-layer rigid-flex schematics: `8x ADS1299` active dry-EEG front-end, analog blanking switches, and `±40 V` 16-channel LIFU pulser.
- **FPGA / STM32H7** deterministic TDM sequencer (`200 ms` frame, `< 10 µs` jitter).
- Independent **STM32G0 + monostable hardware Watchdog** safety PCB.

### 3. Real-Time DSP & Control Engineers
- Gap-aware spectral estimation (`140 ms` acquisition / `60 ms` blanked TDM frames) for `delta`, `theta`, `alpha/beta`, and `40 Hz` gamma.
- Adaptive RLS EOG/EMG artifact rejection and real-time epileptiform/arousal detectors.
- System identification and adaptive PID / MPC tuning for the lucid-REM stability window.

### 4. Neuroscientists & Sleep Researchers
- Validation of dlPFC `40 Hz` gamma + `theta/delta` biomarkers for lucid REM induction without micro-arousals.
- IRB protocol templates, polysomnography (PSG) scoring alignment, and craniocerebral cooling recovery metrics.

### 5. Mechanical & Thermal Designers
- Ergonomic, side-sleeper-friendly headset chassis (`< 320 g` target) with constant-force transducer bezels.
- Silent (`< 18 dBA`) closed-loop Peltier + liquid micro-channel cooling manifold.

---

## How to Contribute

1. Fork the repository and create a feature branch (`git checkout -b feat/your-module`).
2. Run the closed-loop simulation before submitting changes to `sim/`:
   ```bash
   python sim/control_loop.py --minutes 45
   ```
3. Document any mathematical, timing, or safety-limit assumptions clearly in `docs/`.
4. Open a Pull Request with a clear summary of verification results.
