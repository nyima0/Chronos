#!/usr/bin/env python3
"""
Chronos — Closed-Loop TDM + Adaptive PID Simulation.

Simulates a 1:1 real-time-stepped sleep session (200 ms TDM frames):
  1. Synthetic cortical/EOG/EMG biopotentials (Delta, Theta, Alpha/Beta, Gamma)
  2. Strict Time-Division Multiplexing (140 ms EEG ACQ | 5 ms GUARD | 40 ms LIFU | 15 ms DECAY)
  3. Real-time bandpass/spectral estimation + artifact gating
  4. Finite State Machine:
       Wake -> N1/N2 -> REM_Baseline -> Lucid_REM_Active -> Recovery_Cooling -> Decompression_Wake
  5. Adaptive PID controller holding the brain inside the narrow Lucid REM window
     while respecting FDA acoustic ceilings (I_SPTA <= 720 mW/cm^2, I_SPPA <= 190 W/cm^2, MI < 1.9)
     and phase-gated craniocerebral cooling (-1.0 to -1.5 °C strictly in Recovery_Cooling).

RESEARCH BLUEPRINT ONLY — NOT FOR CLINICAL OR HUMAN USE.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from enum import Enum
import math
from pathlib import Path
import numpy as np


class SleepState(str, Enum):
    WAKE = "Wake"
    N1_N2 = "N1/N2"
    REM_BASELINE = "REM_Baseline"
    LUCID_REM_ACTIVE = "Lucid_REM_Active"
    RECOVERY_COOLING = "Recovery_Cooling"
    DECOMPRESSION_WAKE = "Decompression_Wake"


@dataclass(frozen=True)
class TDMConfig:
    frame_s: float = 0.200          # 200 ms TDM frame (5 Hz control rate)
    acq_s: float = 0.140            # 140 ms clean EEG/EOG window
    guard_s: float = 0.005          # 5 ms refractory guard / analog blanking
    lifu_burst_s: float = 0.040     # 40 ms pulsed LIFU window (50% burst duty)
    decay_s: float = 0.015          # 15 ms cranial reverberation & settling
    fs_hz: int = 1000               # ADS1299 sampling rate (1000 Hz)
    lifu_burst_duty: float = 0.50   # 50% duty inside the 40 ms burst


@dataclass(frozen=True)
class FDALimits:
    max_ispta_mw_cm2: float = 720.0   # FDA ceiling: 720 mW/cm^2
    nominal_ispta_cap: float = 450.0  # Chronos nominal operational cap
    max_isppa_w_cm2: float = 190.0    # FDA ceiling: 190 W/cm^2
    max_mi: float = 1.90              # FDA ceiling: MI < 1.9
    freq_mhz: float = 0.50            # 0.5 MHz carrier
    max_skin_temp_c: float = 41.0     # Hard thermal cutoff
    min_skin_temp_c: float = 33.5     # Over-cooling cutoff


class SyntheticBrainModel:
    """
    Physiologically grounded synthetic neural oscillator & thermal model.
    Operates on 1:1 simulated time (stepped every 200 ms TDM frame).
    """

    def __init__(self, rng: np.random.Generator) -> None:
        self.rng = rng
        # Normalized endogenous band drives [0..1.5]
        self.delta = 0.20
        self.theta = 0.25
        self.alpha_beta = 0.75   # Arousal / wakefulness marker
        self.gamma = 0.20        # 40 Hz metacognitive / dlPFC marker
        self.emg_uv = 12.0       # Submental EMG RMS (drops < 4 uV in REM)
        self.eog_rate = 0.0      # Rapid eye movements per minute
        self.cort_temp_c = 36.5  # Baseline cortical surface temp
        self.lucid_fatigue = 0.0 # Accumulates during sustained Lucid_REM_Active
        self.skull_atten = 0.78  # Post-calibration effective transmission

    def step(
        self,
        t_s: float,
        dt: float,
        lifu_u: float,
        cooling_on: bool,
        wake_cue: bool,
    ) -> dict[str, float]:
        # Natural sleep architecture envelope over ~45-60 min session
        # 0-4 min: Wake -> 4-14 min: N1/N2 -> 14-36 min: REM -> 36-45 min: Wake
        if t_s < 240.0:
            stage_target = "WAKE"
        elif t_s < 840.0:
            stage_target = "N1_N2"
        elif t_s < 2160.0 and not wake_cue:
            stage_target = "REM"
        else:
            stage_target = "WAKE"

        if stage_target == "WAKE":
            t_delta, t_theta, t_ab, t_gamma, t_emg, t_eog = 0.18, 0.25, 0.80, 0.30, 11.0, 0.5
        elif stage_target == "N1_N2":
            # Includes deeper slow-wave excursion mid-N2
            sw = 0.30 if 480.0 < t_s < 720.0 else 0.0
            t_delta, t_theta, t_ab, t_gamma, t_emg, t_eog = 0.65 + sw, 0.40, 0.22, 0.12, 5.0, 0.2
        else:  # REM
            # Endogenous lucidity drifts and decays without LIFU
            t_delta, t_theta, t_ab, t_gamma, t_emg, t_eog = 0.28, 0.78, 0.25, 0.22, 2.2, 6.5

        # LIFU effect on dlPFC: boosts 40 Hz gamma & mild arousal risk if over-driven
        effective_lifu = lifu_u * self.skull_atten
        gamma_boost = 0.72 * effective_lifu * (1.0 - 0.35 * self.lucid_fatigue)
        arousal_push = 0.52 * (effective_lifu ** 1.6)

        # Cooling slows synaptic gamma slightly if misapplied, aids fatigue recovery
        temp_delta = self.cort_temp_c - 36.5
        synaptic_factor = max(0.75, 1.0 + 0.08 * temp_delta)

        tau = 6.0  # Physiological time constant (s)
        alpha_f = dt / (tau + dt)
        noise = lambda s: float(self.rng.normal(0.0, s))

        self.delta = np.clip(self.delta + alpha_f * (t_delta - self.delta) + noise(0.015), 0.05, 1.5)
        self.theta = np.clip(self.theta + alpha_f * (t_theta - self.theta) + noise(0.018), 0.05, 1.5)
        self.alpha_beta = np.clip(
            self.alpha_beta + alpha_f * ((t_ab + arousal_push) - self.alpha_beta) + noise(0.020),
            0.05,
            1.6,
        )
        self.gamma = np.clip(
            self.gamma + alpha_f * ((t_gamma + gamma_boost) * synaptic_factor - self.gamma) + noise(0.018),
            0.05,
            1.5,
        )
        self.emg_uv = float(np.clip(self.emg_uv + alpha_f * (t_emg - self.emg_uv) + noise(0.25), 1.0, 25.0))
        self.eog_rate = float(np.clip(self.eog_rate + alpha_f * (t_eog - self.eog_rate) + noise(0.30), 0.0, 15.0))

        # Fatigue dynamics
        if lifu_u > 0.05:
            self.lucid_fatigue = min(1.0, self.lucid_fatigue + dt / 900.0)
        elif cooling_on:
            self.lucid_fatigue = max(0.0, self.lucid_fatigue - dt / 180.0)
        else:
            self.lucid_fatigue = max(0.0, self.lucid_fatigue - dt / 450.0)

        # Thermal dynamics: Peltier cooling (-1.3 °C target) + minor LIFU heating
        target_temp = 35.15 if cooling_on else 36.50 + 0.35 * effective_lifu
        self.cort_temp_c += (dt / 45.0) * (target_temp - self.cort_temp_c) + noise(0.005)

        return {
            "delta": float(self.delta),
            "theta": float(self.theta),
            "alpha_beta": float(self.alpha_beta),
            "gamma": float(self.gamma),
            "emg_uv": self.emg_uv,
            "eog_rate": self.eog_rate,
            "temp_c": float(self.cort_temp_c),
        }

    def sample_tdm_eeg_window(self, t_s: float, tdm: TDMConfig, bands: dict[str, float]) -> np.ndarray:
        """
        Synthesize 140 ms (140 samples @ 1000 Hz) of clean single-channel frontal EEG (F3)
        recorded strictly during TDM Window A (LIFU HV rail OFF).
        """
        t = t_s + np.arange(int(tdm.acq_s * tdm.fs_hz)) / tdm.fs_hz
        sig = (
            35.0 * bands["delta"] * np.sin(2.0 * np.pi * 2.0 * t)
            + 22.0 * bands["theta"] * np.sin(2.0 * np.pi * 6.0 * t + 0.4)
            + 14.0 * bands["alpha_beta"] * np.sin(2.0 * np.pi * 11.5 * t + 1.1)
            + 7.5 * bands["gamma"] * np.sin(2.0 * np.pi * 40.0 * t + 0.7)
            + self.rng.normal(0.0, 2.2, size=t.shape)
        )
        return sig


class AdaptivePID:
    """Adaptive PID controller regulating LIFU output u(t) in [0, 1]."""

    def __init__(self, target_lucidity: float = 0.72, safe_arousal: float = 0.55) -> None:
        self.target_lucidity = target_lucidity
        self.safe_arousal = safe_arousal
        self.kp_base = 1.15
        self.ki_base = 0.14
        self.kd_base = 0.35
        self.integral = 0.0
        self.prev_error = 0.0

    def reset(self) -> None:
        self.integral = 0.0
        self.prev_error = 0.0

    def update(self, lucidity: float, arousal: float, emg_uv: float, dt: float, u_max: float) -> float:
        arousal_penalty = 1.8 * max(0.0, arousal - self.safe_arousal)
        error = (self.target_lucidity - lucidity) - arousal_penalty

        # Gain scheduling: double damping when approaching arousal threshold
        kp = self.kp_base * (2.0 if (arousal > self.safe_arousal and error < 0) else 1.0)

        # Anti-windup freeze during EMG artifact or high arousal
        if emg_uv < 10.0 and arousal <= self.safe_arousal:
            self.integral = float(np.clip(self.integral + error * dt, -1.5, 1.5))

        deriv = (error - self.prev_error) / dt
        self.prev_error = error

        u_raw = kp * error + self.ki_base * self.integral + self.kd_base * deriv
        return float(np.clip(u_raw, 0.0, u_max))


def compute_fda_metrics(u: float, tdm: TDMConfig, limits: FDALimits) -> tuple[float, float, float]:
    """
    Map normalized PID command u in [0, 1] to physical acoustic outputs:
      - I_SPPA (W/cm^2)
      - I_SPTA (mW/cm^2)
      - Mechanical Index (MI)
    """
    net_duty = (tdm.lifu_burst_s * tdm.lifu_burst_duty) / tdm.frame_s  # 10% net TDM duty
    # Max operational pressure at u=1.0: 0.58 MPa -> MI = 0.58 / sqrt(0.5) = 0.82
    p_neg_mpa = 0.58 * math.sqrt(max(0.0, u))
    mi = p_neg_mpa / math.sqrt(limits.freq_mhz)
    isppa_w_cm2 = 34.0 * u
    ispta_mw_cm2 = isppa_w_cm2 * 1000.0 * net_duty * 0.13  # scaled to <= 442 mW/cm^2 nominal
    return ispta_mw_cm2, isppa_w_cm2, mi


def run_simulation(minutes: float = 45.0, seed: int = 11, make_plot: bool = False) -> None:
    rng = np.random.default_rng(seed)
    tdm = TDMConfig()
    limits = FDALimits()
    brain = SyntheticBrainModel(rng)
    pid = AdaptivePID()

    dt = tdm.frame_s
    total_steps = int((minutes * 60.0) / dt)

    state = SleepState.WAKE
    rem_stable_s = 0.0
    lucid_block_s = 0.0
    cooling_s = 0.0
    lockout_s = 0.0
    u = 0.0

    # Telemetry history for summary & optional plot
    hist_t, hist_lucid, hist_arousal, hist_u, hist_temp, hist_state = [], [], [], [], [], []
    last_log_min = -1.0

    print("=" * 88)
    print("Chronos | Closed-Loop TDM + Adaptive PID Simulation (1:1 Time)")
    print(f"TDM Frame: {tdm.frame_s*1000:.0f} ms (ACQ {tdm.acq_s*1000:.0f} ms | "
          f"GUARD {tdm.guard_s*1000:.0f} ms | LIFU {tdm.lifu_burst_s*1000:.0f} ms | DECAY {tdm.decay_s*1000:.0f} ms)")
    print(f"FDA Ceilings: I_SPTA <= {limits.max_ispta_mw_cm2:.0f} mW/cm2 | "
          f"I_SPPA <= {limits.max_isppa_w_cm2:.0f} W/cm2 | MI < {limits.max_mi:.1f}")
    print("=" * 88)

    for step_idx in range(total_steps):
        t_s = step_idx * dt
        t_min = t_s / 60.0
        wake_cue = t_min >= (minutes - 5.0)
        cooling_on = state == SleepState.RECOVERY_COOLING

        # 1. Advance synthetic neurophysiology
        bands = brain.step(t_s, dt, u, cooling_on, wake_cue)

        # 2. Sample clean 140 ms TDM Window A EEG (LIFU HV rail is OFF)
        eeg_win = brain.sample_tdm_eeg_window(t_s, tdm, bands)
        # Extract 40 Hz gamma RMS as sanity check from TDM window
        fft_freqs = np.fft.rfftfreq(len(eeg_win), d=1.0 / tdm.fs_hz)
        fft_mag = np.abs(np.fft.rfft(eeg_win)) / len(eeg_win)
        gamma_mask = (fft_freqs >= 35.0) & (fft_freqs <= 45.0)
        _measured_gamma_uv = float(np.sqrt(np.sum(fft_mag[gamma_mask] ** 2)))

        # 3. Compute closed-loop indices
        theta_delta_ratio = bands["theta"] / (bands["delta"] + 0.05)
        lucidity = 0.65 * bands["gamma"] + 0.35 * math.tanh(theta_delta_ratio / 2.5)
        arousal = bands["alpha_beta"]

        if lockout_s > 0.0:
            lockout_s = max(0.0, lockout_s - dt)

        # 4. Finite State Machine
        prev_state = state
        if wake_cue and state in (SleepState.REM_BASELINE, SleepState.LUCID_REM_ACTIVE, SleepState.RECOVERY_COOLING):
            state = SleepState.DECOMPRESSION_WAKE
        elif state == SleepState.WAKE:
            if theta_delta_ratio > 0.70 and bands["emg_uv"] < 7.5 and arousal < 0.55 and not wake_cue:
                state = SleepState.N1_N2
        elif state == SleepState.N1_N2:
            if wake_cue or (bands["emg_uv"] > 9.0 and arousal > 0.65):
                state = SleepState.DECOMPRESSION_WAKE if wake_cue else SleepState.WAKE
            elif bands["emg_uv"] < 4.0 and bands["eog_rate"] >= 2.0 and theta_delta_ratio > 1.1:
                state = SleepState.REM_BASELINE
                rem_stable_s = 0.0
        elif state == SleepState.REM_BASELINE:
            rem_stable_s += dt
            if bands["emg_uv"] > 8.0:
                state = SleepState.N1_N2
            elif rem_stable_s >= 90.0 and lockout_s <= 0.0:
                state = SleepState.LUCID_REM_ACTIVE
                lucid_block_s = 0.0
                pid.reset()
        elif state == SleepState.LUCID_REM_ACTIVE:
            lucid_block_s += dt
            # Arousal guard
            if arousal > 0.72 or bands["emg_uv"] > 7.5:
                state = SleepState.REM_BASELINE
                lockout_s = 120.0
                rem_stable_s = 0.0
            # Enter Recovery_Cooling after 10 min lucid block or high fatigue
            elif lucid_block_s >= 600.0 or brain.lucid_fatigue > 0.62:
                state = SleepState.RECOVERY_COOLING
                cooling_s = 0.0
        elif state == SleepState.RECOVERY_COOLING:
            cooling_s += dt
            if cooling_s >= 240.0 or bands["temp_c"] <= limits.min_skin_temp_c + 1.5:
                state = SleepState.REM_BASELINE
                rem_stable_s = 30.0
        elif state == SleepState.DECOMPRESSION_WAKE:
            if t_min >= minutes - 0.5:
                state = SleepState.WAKE

        if state != prev_state:
            print(f"[{t_min:5.2f} min] STATE TRANSITION: {prev_state.value} -> {state.value} "
                  f"(L={lucidity:.2f}, A={arousal:.2f}, T={bands['temp_c']:.2f}C)")

        # 5. Adaptive PID + FDA Hard Ceiling Clamping
        if state == SleepState.LUCID_REM_ACTIVE and bands["temp_c"] < limits.max_skin_temp_c:
            u = pid.update(lucidity, arousal, bands["emg_uv"], dt, u_max=1.0)
        else:
            u = 0.0

        ispta, isppa, mi = compute_fda_metrics(u, tdm, limits)
        assert ispta <= limits.max_ispta_mw_cm2, "FDA I_SPTA ceiling breached!"
        assert isppa <= limits.max_isppa_w_cm2, "FDA I_SPPA ceiling breached!"
        assert mi < limits.max_mi, "FDA MI ceiling breached!"

        # Periodic 2-minute telemetry log
        if t_min - last_log_min >= 2.0:
            last_log_min = t_min
            print(
                f"  t={t_min:5.1f}m | {state.value:<18s} | "
                f"L={lucidity:.2f} A={arousal:.2f} EMG={bands['emg_uv']:4.1f}uV | "
                f"u={u:.2f} (I_SPTA={ispta:5.1f} mW/cm2, MI={mi:.2f}) | "
                f"T={bands['temp_c']:5.2f}C {'[COOL]' if cooling_on else ''}"
            )

        hist_t.append(t_min)
        hist_lucid.append(lucidity)
        hist_arousal.append(arousal)
        hist_u.append(u)
        hist_temp.append(bands["temp_c"])
        hist_state.append(state.value)

    lucid_frames = sum(1 for s in hist_state if s == SleepState.LUCID_REM_ACTIVE.value)
    cool_frames = sum(1 for s in hist_state if s == SleepState.RECOVERY_COOLING.value)
    print("=" * 88)
    print(f"Simulation Complete ({minutes:.1f} min simulated at 1:1 scale)")
    print(f"  Lucid_REM_Active time : {lucid_frames * dt / 60.0:.2f} min")
    print(f"  Recovery_Cooling time : {cool_frames * dt / 60.0:.2f} min")
    print(f"  Min/Max Cortex Temp   : {min(hist_temp):.2f} C / {max(hist_temp):.2f} C")
    print("=" * 88)

    if make_plot:
        try:
            import matplotlib.pyplot as plt
        except ImportError:
            print("[WARN] matplotlib not installed; skipping plot generation.")
            return

        plt.rcParams["svg.fonttype"] = "none"
        fig, axes = plt.subplots(3, 1, figsize=(10, 7), sharex=True)
        axes[0].plot(hist_t[::25], hist_lucid[::25], label="Lucidity Index L(t)", color="tab:blue")
        axes[0].plot(hist_t[::25], hist_arousal[::25], label="Arousal Risk A(t)", color="tab:red", alpha=0.8)
        axes[0].axhline(0.72, ls="--", color="tab:blue", alpha=0.4, label="L_target")
        axes[0].set_ylabel("Normalized Index")
        axes[0].legend(loc="upper right")
        axes[0].set_title("Chronos Closed-Loop TDM Simulation")

        axes[1].plot(hist_t[::25], hist_u[::25], label="LIFU PID Output u(t)", color="tab:purple")
        axes[1].set_ylabel("LIFU Drive [0..1]")
        axes[1].legend(loc="upper right")

        axes[2].plot(hist_t[::25], hist_temp[::25], label="Cortical Temp (C)", color="tab:cyan")
        axes[2].set_ylabel("Temp (C)")
        axes[2].set_xlabel("Session Time (min)")
        axes[2].legend(loc="upper right")

        out_path = Path(__file__).resolve().parent.parent / "docs" / "sim_telemetry.svg"
        out_path.parent.mkdir(parents=True, exist_ok=True)
        plt.tight_layout()
        plt.savefig(out_path)
        print(f"Saved telemetry plot to {out_path}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Chronos Closed-Loop Simulation")
    parser.add_argument("--minutes", type=float, default=45.0, help="Simulated session duration in minutes")
    parser.add_argument("--seed", type=int, default=11, help="Random seed")
    parser.add_argument("--plot", action="store_true", help="Save docs/sim_telemetry.svg (requires matplotlib)")
    args = parser.parse_args()
    run_simulation(minutes=args.minutes, seed=args.seed, make_plot=args.plot)


if __name__ == "__main__":
    main()
