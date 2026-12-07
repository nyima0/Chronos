# OpenChronos-BCI

> **⚠️ RESEARCH BLUEPRINT & SAFETY DISCLAIMER**
>
> **OpenChronos-BCI** is an open-source **research blueprint and hardware/software architecture concept**. It is **NOT** a medical device, has **NOT** been evaluated or cleared by the FDA, EMA, or any other regulatory body, and is **NOT** intended to diagnose, treat, cure, or prevent any disease or sleep disorder.
>
> Transcranial focused ultrasound (LIFU) carries inherent biophysical risks (thermal heating, mechanical cavitation, unintended neuromodulation). **Do not** build or apply any acoustic stimulation hardware to human subjects without Institutional Review Board (IRB) approval, calibrated hydrophone verification, and certified hardware safety interlocks.

**OpenChronos-BCI** (Chronos, Revision 11) is an engineering concept for a closed-loop, non-invasive neural interface designed to induce, stabilize, and safely terminate **lucid REM sleep** in real time (`1:1`), combining **64-channel dry active EEG + EOG**, **0.5 MHz phased-array Low-Intensity Focused Ultrasound (LIFU)** targeting the dorsolateral prefrontal cortex (**dlPFC**), and **phase-gated craniocerebral cooling**.

---

## Core Engineering Principles

1. **Real-Time Operation (`1:1` Time Scale)**
   No pseudoscientific "100x time dilation." Cognitive efficiency is achieved by restoring metacognitive awareness (selective `~40 Hz` gamma and dlPFC excitability modulation) while preserving endogenous REM-sleep neurophysiology and muscle atonia.
2. **Strict Time-Division Multiplexing (TDM)**
   EEG/EOG acquisition and LIFU emission never overlap in time. Each `200 ms` control frame is divided into:
   - `140 ms` clean biopotential acquisition (`EEG + EOG`)
   - `5 ms` pre-stimulation refractory guard + ADC blanking
   - `40 ms` pulsed LIFU burst (`0.5 MHz`, `PRF = 1 kHz`, `DC = 50%`)
   - `15 ms` acoustic reverberation & electrode settling decay
3. **Load / Recovery Phase Separation**
   Localized craniocerebral cooling (`-1.0°C` to `-1.5°C` cortical-surface delta via Peltier + closed-loop liquid micro-channel) is **strictly forbidden** during `Lucid_REM_Active` so synaptic conduction velocity is not slowed. Cooling activates **only** during `Recovery_Cooling` (inter-session pauses or N3 transitions).
4. **Defense-in-Depth Safety**
   - Hard-enforced FDA-aligned transcranial ultrasound ceilings: `I_SPTA <= 720 mW/cm²`, `I_SPPA <= 190 W/cm²`, `MI < 1.9` (design target operates well below ceilings: `I_SPTA <= 450 mW/cm²`, `MI <= 0.85`).
   - Independent **hardware Watchdog MCU** (STM32G0 / hardware monostable) that physically cuts the LIFU boost rail (`HV_EN`) if software hangs, thermal limits trip, or epileptiform spikes are detected.

---

## System Architecture

```mermaid
flowchart TB
    subgraph Sensors["Biopotential Acquisition (TDM Window: 0-140 ms)"]
        EEG["64-ch Dry Active EEG + 4-ch EOG"]
        IMP["Real-Time Impedance Monitor (AC 31.25 Hz)"]
        AFE["24-bit ADS1299 AFE + Analog Blanking Switch"]
        EEG --> AFE
        IMP --> AFE
    end

    subgraph DSP["Real-Time DSP & Closed-Loop Controller"]
        FILT["Bandpass + Notch + EMG/EOG Artifact Rejection"]
        FEAT["Spectral Estimator: Delta (0.5-4), Theta (4-8), Gamma (~40 Hz)"]
        FSM["State Machine: Wake -> N1/N2 -> REM_Baseline -> Lucid_REM_Active -> Recovery_Cooling -> Decompression_Wake"]
        PID["Adaptive PID Controller (Target: Gamma/Theta-Delta Window)"]
        FILT --> FEAT --> FSM --> PID
    end

    subgraph Safety["Independent Hardware Safety Layer"]
        WD["Hardware Watchdog MCU + Monostable Cutoff"]
        SEIZ["Epileptiform / Arousal Guard"]
        THERM["NTC / Skin Temp Sensors (<= 41°C Max, Cooling Target -1.5°C)"]
    end

    subgraph Actuators["Actuation (TDM Window: 145-185 ms & Recovery)"]
        LIFU["0.5 MHz 16-ch Phased LIFU Array (dlPFC F3/F4) + Skull Echo Calib"]
        COOL["Peltier + Liquid Micro-Loop (Active ONLY in Recovery_Cooling)"]
    end

    AFE --> FILT
    PID -->|"Burst Duty & Power"| LIFU
    FSM -->|"Phase Gate"| COOL
    WD -->|"HV_EN Hardware Interlock"| LIFU
    SEIZ --> WD
    THERM --> WD
    THERM --> COOL
```

---

## Repository Structure

```text
OpenChronos-BCI/
├── README.md                  # Project overview, disclaimer, architecture & quickstart
├── CONTRIBUTING.md            # Contributor guide & open engineering roles
├── docs/
│   ├── ARCHITECTURE.md        # Acoustics, EEG/EOG topology, TDM timings, PID math, thermal loop
│   └── SAFETY_AND_LIMITS.md   # FDA acoustic limits, Watchdog interlocks, blind-spot mitigations
└── sim/
    ├── control_loop.py        # Closed-loop TDM + State Machine + Adaptive PID simulation
    └── requirements.txt       # Python dependencies (numpy; matplotlib optional)
```

---

## Running the Simulation

The simulation in `sim/control_loop.py` models a full sleep-to-lucid-to-recovery session (`1:1` virtual time-stepped at `200 ms` TDM frames):
- Synthetic neural oscillator dynamics (`delta`, `theta`, `alpha/beta`, `gamma`, EOG saccades, EMG tone, and motion/EMG noise)
- Skull attenuation & TDM acquisition/stimulation blanking windows
- State machine transitions (`Wake -> N1/N2 -> REM_Baseline -> Lucid_REM_Active -> Recovery_Cooling -> Decompression_Wake`)
- Adaptive PID controller regulating LIFU power/duty cycle to hold the brain inside the narrow **lucid window** (avoiding both lucidity loss and cortical arousal/awakening)
- Thermal envelope & FDA acoustic ceiling clamping (`I_SPTA`, `I_SPPA`, `MI`)

### Quickstart

```bash
cd sim
pip install -r requirements.txt
python control_loop.py
```

Optional flags:
```bash
# Save simulation telemetry plot (requires matplotlib)
python control_loop.py --plot

# Custom session duration in minutes (default: 45 min simulated)
python control_loop.py --minutes 60
```

---

## Roadmap

- **Rev 11 (Current — Research Blueprint):** Complete system architecture, TDM timing budget, adaptive PID control law, FDA safety envelope, and Python closed-loop simulator.
- **Rev 12 (Acoustic & FEM Modeling):** `k-Wave` 3D transcranial acoustic field simulation across CT-derived skull thickness percentiles (`3.5–9.0 mm`) and dry-coupling gel-pad attenuation characterization.
- **Rev 13 (Hardware Rev A):** 8-layer rigid-flex AFE + HV pulser schematics (KiCad), STM32H7 + FPGA TDM sequencer firmware, and independent STM32G0 hardware Watchdog PCB.
- **Rev 14 (Benchtop Verification):** Hydrophone water-tank beam mapping (`I_SPPA`, `I_SPTA`, `MI`, `-6 dB` focal volume) and phantom thermal-cycling tests.

---

## License

Proposed open-source dual licensing for hardware/docs (**CERN-OHL-S v2** / **CC-BY-4.0**) and firmware/simulation (**MIT**). See `LICENSE` for software/simulation terms.
