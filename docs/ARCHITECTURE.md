# OpenChronos-BCI — Engineering Architecture (Revision 11)

This document specifies the acoustic, electrophysiological, real-time DSP, closed-loop control, and thermal engineering of the **OpenChronos-BCI** headset.

---

## 1. Acoustics & Transcranial LIFU Hardware

### 1.1 Frequency & Phased-Array Geometry (0.5 MHz, 16-Channel)
- **Carrier Frequency ($f_0$):** `500 kHz` (`0.5 MHz`), selected as the optimal trade-off between transcranial transmission efficiency (skull attenuation $\approx 10\text{--}15\text{ dB}$ at `0.5 MHz` vs. `> 25 dB` at `1.0 MHz`) and spatial focal resolution ($\lambda_{\text{brain}} \approx 3.08\text{ mm}$ at $c = 1540\text{ m/s}$).
- **Target Anatomy:** Superficial **dorsolateral prefrontal cortex (dlPFC)** — bilateral or dominant-hemisphere Brodmann Areas 9/46, located beneath **F3 / F4** (10–20 system), at cortical depth `12–22 mm` from the outer scalp.
- **Array Topology:** Two conformal `2x4` (or `16`-element annular-sectored) PZT-5A / 1–3 piezocomposite arrays (`element pitch = 3.5 mm`, total aperture `~28 mm x 18 mm`) positioned over F3 and F4.
  - Electronic steering range: `±8 mm` lateral, `10–28 mm` axial depth.
  - `-6 dB` focal zone: `~3.5 mm` lateral × `~10 mm` axial, confining acoustic energy to superficial dlPFC gray matter while sparing deep subcortical nuclei.

### 1.2 MRI-Free Skull Attenuation & Phase Compensation
Because consumer/research headsets cannot require a prior structural MRI/CT scan for every user, OpenChronos-BCI uses a **two-stage MRI-free calibration** before each sleep session (`Wake` phase):
1. **A-Mode Pulse-Echo Skull Thickness Estimation:**
   Each transducer element emits a ultra-low-energy diagnostic ping (`MI < 0.05`, `2 cycles` at `0.5 MHz` + wideband `2.0 MHz` harmonic check) and records backscattered reflections from the outer table ($t_1$) and inner table ($t_2$) of the frontal bone:
   $$d_{\text{skull}, i} = \frac{c_{\text{bone}} \cdot (t_{2,i} - t_{1,i})}{2}, \quad c_{\text{bone}} \approx 2850\text{ m/s}$$
2. **Population-Averaged Acoustic Model + Phase Conjugation:**
   - Using $d_{\text{skull}, i}$ and empirical frontal-bone attenuation ($\alpha_{\text{bone}} \approx 1.3\text{ Np/cm}$ at `0.5 MHz`), per-element driving amplitude $A_i$ is scaled by $\exp(+\alpha_{\text{bone}} d_{\text{skull}, i})$ (capped by element voltage limits) to normalize intracranial pressure.
   - Phase delay $\Delta \phi_i$ compensates for both geometric path-length to the F3/F4 focal target and the phase shift caused by bone vs. soft-tissue speed mismatch:
     $$\Delta \phi_i = 2\pi f_0 \left( \frac{r_i - r_0}{c_{\text{brain}}} + d_{\text{skull}, i} \left( \frac{1}{c_{\text{bone}}} - \frac{1}{c_{\text{brain}}} \right) \right)$$

### 1.3 Dry-Coupling Acoustic Interface (Sleep Ergonomics)
Traditional ultrasound gel dries out within 1–2 hours and ruins sleep ergonomics. OpenChronos-BCI uses:
- **Replaceable Cross-Linked Hydrogel / Silicone Elastomer Couplant Pads** (`Shore 00-20`, acoustic impedance $Z \approx 1.48\text{ MRayl}$, thickness `2.0 mm`) seated inside a compliant spring-loaded transducer bezel (`1.5–2.5 N` constant contact force).
- **Acoustic Contact Check:** Before every LIFU burst, a `1-cycle` low-voltage impedance/echo check verifies pad-to-skin coupling; if an air gap is detected (user rolled onto side), stimulation on that hemisphere is inhibited.

---

## 2. Biopotential Sensing: 64-ch Dry Active EEG + EOG

- **EEG Array:** `64` spring-loaded gold-plated / Ag-AgCl polymer-tip **dry active electrodes** following a modified `10-10` layout with dense frontal/prefrontal coverage (`Fp1, Fp2, AF3, AF4, F3, F4, F5, F6, FC3, FC4, Cz, Pz, O1, O2`, etc.). Each electrode integrates a local unity-gain JFET/CMOS buffer (`Z_in > 1 GΩ`, input-referred noise `< 0.8 µV_rms` `0.5–100 Hz`) to eliminate cable motion artifacts.
- **EOG Channels:** `4` bipolar/referenced EOG channels (`HEOG-L, HEOG-R, VEOG-U, VEOG-L`) around the orbital rim to detect **rapid eye movements (REMs)** (`0.5–5 Hz` conjugate saccades `> 50 µV`).
- **Submental EMG (Optional / Chin Strap or Mastoid Proxy):** `2` channels (`EMG1, EMG2`, `20–250 Hz` RMS) to confirm **REM muscle atonia** (`EMG_RMS < 4 µV`) and distinguish true REM from wakeful eye movements.
- **ADC Front-End:** `8x ADS1299` (24-bit simultaneous-sampling sigma-delta ADCs, `fs = 1000 Hz`, PGA gain `24x`) synchronized via a shared master clock on the FPGA.

---

## 3. Time-Division Multiplexing (TDM) & Real-Time DSP

### 3.1 TDM Timing Diagram (`200 ms` Frame = `5 Hz` Control Rate)
To guarantee **zero electromagnetic, ground-bounce, or acoustic crosstalk** between the `±40 V` LIFU pulser and `µV`-level EEG front-end, sensing and stimulation are strictly orthogonal in time:

```text
|<---------------------------------- 200 ms TDM Frame (5 Hz) ---------------------------------->|
|                                                                                               |
| 0 ms                 140 ms  145 ms                 185 ms  200 ms                            |
| |==== EEG/EOG ACQ ====| GUARD |==== LIFU BURST ====| DECAY |                                  |
| |   140 samples @1kHz |  5 ms | 40 ms @ 1kHz PRF   | 15 ms |                                  |
| |  LIFU HV Rail: OFF  | BLANK |  50% Duty (20 ms   | BLANK |                                  |
| |  AFE Switches: ON   |  ADC  |  active acoustic)  |  ADC  |                                  |
```

1. **Window A (`0–140 ms`, `140 ms`):** `LIFU HV` rail is physically isolated via MOSFET series switches. `ADS1299` records `140` clean samples/channel at `1000 Hz`.
2. **Window B (`140–145 ms`, `5 ms`):** **Refractory Guard & Analog Blanking.** AFE input switches clamp to reference (`V_REF`), protecting input buffers from HV switching transients; DSP flushes the current frame buffer.
3. **Window C (`145–185 ms`, `40 ms`):** **LIFU Burst.** Pulsed `0.5 MHz` ultrasound (`PRF = 1000 Hz`, `50%` duty cycle = `500 µs` ON / `500 µs` OFF, modulated by PID amplitude/duty scaler `u(t) ∈ [0, 1]`).
4. **Window D (`185–200 ms`, `15 ms`):** **Acoustic Reverberation & Electrode Settling.** Cranial reverberation decays (`> 60 dB` within `3–5 ms`), and AFE RC-coupled bias networks settle before Window A resumes.

### 3.2 Real-Time DSP Pipeline
Because Window A provides `140 ms` contiguous segments at `5 Hz`, spectral estimation uses a **zero-padded / sliding ring buffer** (`1.0 s` = `5` recent clean frames stitched with Hermite/linear interpolation across the `60 ms` blanked gaps, valid for `<= 45 Hz` bands when gap-aware Lomb-Scargle or AR-interpolated Welch PSD is applied):
1. **Notch & Bandpass:** `50/60 Hz` IIR notch + `0.5–48 Hz` 4th-order Butterworth bandpass (zero-phase SOS).
2. **Artifact Rejection:**
   - **EOG Saccade Regression:** Adaptive RLS filter removes `HEOG/VEOG` projection from frontal EEG (`Fp1, Fp2, F3, F4`).
   - **EMG Suppression:** High-frequency (`70–150 Hz`) power monitor flags muscle bursts; frames with `EMG_RMS > 12 µV` freeze PID integration (anti-windup).
3. **Band Power Extraction (`µV²/Hz`):**
   - **Delta ($\delta$):** `0.5–4.0 Hz` (deep sleep / N3 marker)
   - **Theta ($\theta$):** `4.0–8.0 Hz` (REM background & memory replay)
   - **Alpha/Beta ($\alpha/\beta$):** `8.0–30.0 Hz` (cortical arousal / awakening risk)
   - **Gamma ($\gamma$):** `36.0–44.0 Hz` (metacognitive / lucid REM marker in dlPFC)

---

## 4. Closed-Loop Mathematics: State Machine & Adaptive PID

### 4.1 Finite State Machine (FSM)
```text
[Wake] ──(Sleep Onset: Theta/Alpha > 1.2, EMG drop)──> [N1/N2]
  ▲                                                      │
  │                                  (REM Detect: EOG Saccades + Atonia + Theta)
  │                                                      ▼
[Decompression_Wake] <──(End of Cycle / Arousal)── [REM_Baseline]
  ▲                                                      │
  │                                  (Stable REM >= 90s, Delta low)
  │                                                      ▼
  └──(Max Session / Wake Trigger)── [Recovery_Cooling] <─┴─> [Lucid_REM_Active]
                                    (Peltier ON: -1.5°C)     (LIFU PID ON, Peltier OFF)
```

- **`Wake`:** Calibration (skull echo + dry electrode impedance). LIFU & Cooling OFF.
- **`N1/N2`:** Passive monitoring. If **N3** (`Delta > 55%` total power for `> 120 s`) is entered, system may trigger `Recovery_Cooling` for glymphatic/metabolic support.
- **`REM_Baseline`:** Confirmed REM (`EMG < 4 µV`, `EOG_saccades >= 2/min`, `Theta/Delta > 1.1`). Waits `90 s` for REM stabilization before enabling LIFU.
- **`Lucid_REM_Active`:** Closed-loop LIFU stimulation active. **Cooling strictly OFF.**
- **`Recovery_Cooling`:** Triggered after a `10–15 min` lucid block, upon lucidity fatigue, or during N3. LIFU OFF; Peltier + liquid loop cools scalp/cortex by `1.0–1.5°C`.
- **`Decompression_Wake`:** Gradual LIFU ramp-down, cooling ramp-back to `36.5°C` neutral, gentle auditory/vibrotactile wake cue if scheduled.

### 4.2 Adaptive PID Control Law
Let the **Lucidity Index** $L(t)$ and **Arousal Risk** $A(t)$ be normalized metrics derived from frontal dlPFC channels (`F3, F4`):
$$L(t) = w_\gamma \cdot \frac{P_\gamma(t)}{P_{\text{ref},\gamma}} + w_{\theta/\delta} \cdot \tanh\left(\frac{P_\theta(t)}{P_\delta(t) + \epsilon}\right), \quad A(t) = \frac{P_{\alpha+\beta}(t)}{P_{\text{ref},\alpha+\beta}}$$

The controller seeks to hold $L(t)$ at setpoint $L_{\text{target}}$ (e.g. `0.72` normalized units) inside the narrow window between **loss of lucidity** ($L < 0.45$) and **awakening** ($A > A_{\text{crit}}$).

Error signal with arousal penalty:
$$e(t) = \big(L_{\text{target}} - L(t)\big) - \lambda_{\text{arousal}} \cdot \max\big(0, A(t) - A_{\text{safe}}\big)$$

Adaptive PID output $u(t) \in [0, 1]$ (scales LIFU burst duty/pressure):
$$u(t) = \text{clamp}\!\left( K_p(t)\,e(t) + K_i(t)\int_0^t e(\tau)\,d\tau + K_d(t)\frac{de(t)}{dt},\; 0,\; u_{\max} \right)$$

- **Gain Scheduling & Anti-Windup:**
  - If $A(t) > A_{\text{safe}}$, $K_p$ for negative error (damping) doubles (`2x`) and $K_i$ freezes to prevent overshoot into `Wake`.
  - $u_{\max}$ is dynamically capped by the **sliding-window FDA thermal/acoustic budget** (`I_SPTA <= 720 mW/cm²`).

---

## 5. Thermal Loop: Piezo Heat Rejection & Phase-Gated Cooling

1. **Piezo Self-Heating Rejection:**
   At `50%` burst duty inside a `20%` TDM frame duty (`10%` net duty), `16` PZT elements dissipate `~1.8 W` total. A copper-graphene heat spreader bonded to the transducer backing layer routes heat into a passive phase-change wax (`PCM-38`, melting point `38°C`) and micro-heatpipe away from the scalp.
2. **Craniocerebral Cooling (`Recovery_Cooling` ONLY):**
   - **Actuator:** Dual miniature Bismuth Telluride (`Bi2Te3`) Peltier modules mounted externally on the rear occipital/parietal frame, coupled via a silent, brushless micro-peristaltic pump (`< 18 dBA`) circulating biocompatible propylene-glycol/water through soft silicone micro-channels over the frontal/temporal pads.
   - **Thermal Target:** Reduces local scalp/outer-cortex temperature by `1.0–1.5°C` (`36.5°C → 35.0°C`) during `Recovery_Cooling` (`5–10 min`), then ramps back to `36.5°C` before the next `Lucid_REM_Active` window so synaptic transmission speed is never impaired during active cognition.

---

## 6. Critical Hardware "Blind Spots" Addressed in Rev 11

1. **Independent Hardware Watchdog MCU:** Software/OS hangs cannot be allowed to leave LIFU energized. A dedicated `STM32G0` + analog `555/monostable` requires a `100 Hz` heartbeat from the DSP and physically opens the `HV_EN` relay if missed for `> 25 ms`.
2. **Continuous Dry-Electrode Impedance Monitoring:** During sleep, head movement shifts dry contacts. A sub-threshold `31.25 Hz`, `10 nA` AC test current measures electrode impedance in real time (`Z < 250 kΩ` valid); degraded channels are dynamically dropped from the spatial average.
3. **Acoustic Contact Loss Detection:** Dry hydrogel pads can lift during side-sleeping. A pre-burst `1-cycle` pulse-echo check detects air-gap reflection (`R > 0.9`) and inhibits that hemisphere's LIFU burst.
4. **Epileptiform Spike & Micro-Arousal Guard:** Real-time line-length / Teager-Kaiser energy operator (TKEO) monitors for high-amplitude spikes (`> 150 µV`, `> 3 Hz` rhythmic) or alpha-burst micro-arousals, immediately dropping `u(t) -> 0` and locking out LIFU for `120 s`.
5. **Acoustic-Silent Mechanical Design:** Sub-`18 dBA` pump isolation and zero-clicking solid-state HV switching (`MOSFET` instead of mechanical relays inside the TDM loop) so the sleeper is never woken by hardware noise.
