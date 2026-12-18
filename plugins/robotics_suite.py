"""5-Domain Embodied Robotics Verifier Suite & 25 Orthogonal Telemetry Engine (TV 14, TV 15, TV 16 + Rotation Queue)."""

from __future__ import annotations

import json
import math
import random
from typing import Any

from .coaching_core import extract_json_object


ROBOTICS_25_TELEMETRY_SPECS: list[dict[str, str]] = [
    {"id": "RTM-01", "key": "friction_margin_n", "domain": "wet_glass_slip", "units": "N"},
    {"id": "RTM-02", "key": "pre_slip_invariant_psi", "domain": "wet_glass_slip", "units": "s^-1"},
    {"id": "RTM-03", "key": "pre_slip_lead_time_ms", "domain": "wet_glass_slip", "units": "ms"},
    {"id": "RTM-04", "key": "high_freq_spectral_power_ratio", "domain": "wet_glass_slip", "units": "ratio"},
    {"id": "RTM-05", "key": "contact_patch_attrition_rate", "domain": "wet_glass_slip", "units": "s^-1"},
    {"id": "RTM-06", "key": "energy_injection_coeff_j", "domain": "quadruped_contact_latency", "units": "J"},
    {"id": "RTM-07", "key": "residual_error_gradient_rad_s", "domain": "quadruped_contact_latency", "units": "rad/s"},
    {"id": "RTM-08", "key": "torque_phase_coherence", "domain": "quadruped_contact_latency", "units": "[-1,1]"},
    {"id": "RTM-09", "key": "deadband_hunting_duty_ratio", "domain": "quadruped_contact_latency", "units": "[0,1]"},
    {"id": "RTM-10", "key": "estimator_zvd_drift_mps", "domain": "quadruped_contact_latency", "units": "m/s"},
    {"id": "RTM-11", "key": "snell_refractive_depth_offset_mm", "domain": "vla_refraction_lag", "units": "mm"},
    {"id": "RTM-12", "key": "extrinsic_angular_magnification_mm", "domain": "vla_refraction_lag", "units": "mm"},
    {"id": "RTM-13", "key": "action_chunk_transport_lag_mm", "domain": "vla_refraction_lag", "units": "mm"},
    {"id": "RTM-14", "key": "specular_void_mismatch_index", "domain": "vla_refraction_lag", "units": "[0,1]"},
    {"id": "RTM-15", "key": "semantic_geometric_dissonance", "domain": "vla_refraction_lag", "units": "mm"},
    {"id": "RTM-16", "key": "velocity_symmetry_index", "domain": "hallway_symmetry_break", "units": "[0,1]"},
    {"id": "RTM-17", "key": "swarm_order_parameter_psi", "domain": "hallway_symmetry_break", "units": "[0,1]"},
    {"id": "RTM-18", "key": "asymmetry_convergence_time_s", "domain": "hallway_symmetry_break", "units": "s"},
    {"id": "RTM-19", "key": "symmetry_resolution_efficiency", "domain": "hallway_symmetry_break", "units": "s^-1"},
    {"id": "RTM-20", "key": "noise_latency_turbulence_product", "domain": "hallway_symmetry_break", "units": "ratio"},
    {"id": "RTM-21", "key": "control_collapse_coeff", "domain": "bimanual_cable_closure", "units": "N/m*s"},
    {"id": "RTM-22", "key": "haptic_visual_discrepancy_ratio", "domain": "bimanual_cable_closure", "units": "SNR"},
    {"id": "RTM-23", "key": "blind_tension_loop_ratio", "domain": "bimanual_cable_closure", "units": "ratio"},
    {"id": "RTM-24", "key": "capstan_tension_margin_n", "domain": "bimanual_cable_closure", "units": "N"},
    {"id": "RTM-25", "key": "elastic_energy_state_residual_j", "domain": "bimanual_cable_closure", "units": "J"},
]


def compute_25_robotics_telemetry(ctx: dict[str, Any] | None = None) -> dict[str, float]:
    """Computes all 25 orthogonal robotics telemetry metrics from physical state inputs."""
    c = ctx or {}
    eps = 1e-6

    # Domain A: Wet-Glass Tactile Slip (RTM-01 .. RTM-05)
    mu = float(c.get("mu", 0.22))
    fn_n = float(c.get("fn_n", 14.0))
    ft_n = float(c.get("ft_n", 2.35))
    ft_dot = float(c.get("ft_dot_nps", 18.0))
    t_macro_ms = float(c.get("t_macro_ms", 68.0))
    t_detect_ms = float(c.get("t_detect_ms", 34.0))
    hf_energy = float(c.get("hf_energy", 4.8))
    lf_energy = float(c.get("lf_energy", 1.5))
    slipped_taxels = float(c.get("slipped_taxels", 12.0))
    total_taxels = max(1.0, float(c.get("total_taxels", 64.0)))
    dt_s = max(1e-4, float(c.get("dt_s", 0.01)))

    friction_margin = mu * fn_n - ft_n
    psi = abs(ft_dot) / max(friction_margin, 0.05)
    lead_time_ms = t_macro_ms - t_detect_ms
    spr_tac = hf_energy / (lf_energy + eps)
    rcpa = (slipped_taxels / total_taxels) / dt_s

    # Domain B: Quadruped Sim-to-Real Contact Latency (RTM-06 .. RTM-10)
    xi_j = float(c.get("energy_injection_j", -0.042))
    reg_rad_s = abs(float(c.get("reg_rad_s", 0.18)))
    pcat = max(-1.0, min(1.0, float(c.get("torque_phase_coherence", 0.91))))
    hunt_duty = max(0.0, min(1.0, float(c.get("deadband_hunting_duty", 0.06))))
    zvd_drift = abs(float(c.get("estimator_zvd_drift_mps", 0.018)))

    # Domain C: VLA Optical Refraction & Action-Chunk Lag (RTM-11 .. RTM-15)
    d_med_m = float(c.get("d_medium_m", 0.035))
    theta_inc_rad = math.radians(float(c.get("theta_inc_deg", 28.0)))
    n_ref = max(1.0001, float(c.get("refractive_index", 1.47)))
    theta_refr = math.asin(min(0.9999, math.sin(theta_inc_rad) / n_ref))
    snell_offset_mm = (
        1000.0
        * d_med_m
        * max(0.0, (math.tan(theta_inc_rad) / max(eps, math.tan(theta_refr)) - 1.0))
        * math.cos(theta_inc_rad)
    )
    z_range_m = float(c.get("z_range_m", 0.85))
    ext_drift_rad = math.radians(abs(float(c.get("extrinsic_drift_deg", 1.2))))
    ext_mag_mm = 1000.0 * z_range_m * 2.0 * math.sin(ext_drift_rad / 2.0)
    v_target_mps = abs(float(c.get("v_target_mps", 0.18)))
    tau_inf_s = float(c.get("tau_inf_s", 0.045))
    chunk_steps = float(c.get("chunk_steps", 8.0))
    chunk_dt_s = float(c.get("chunk_dt_s", 0.02))
    chunk_lag_mm = 1000.0 * v_target_mps * (tau_inf_s + 0.5 * chunk_steps * chunk_dt_s)
    rgb_conf = max(0.0, min(1.0, float(c.get("rgb_conf", 0.94))))
    depth_var = max(0.0, float(c.get("depth_var_m2", 0.0004)))
    noise_floor = max(1e-6, float(c.get("depth_noise_floor_m2", 0.0010)))
    svmi = rgb_conf * min(1.0, depth_var / noise_floor)
    p_grasped = max(0.0, min(1.0, float(c.get("p_grasped", 0.92))))
    grasp_err_mm = abs(float(c.get("grasp_err_mm", 1.4)))
    sgd_mm = p_grasped * grasp_err_mm

    # Domain D: Warehouse Symmetric Hallway Deadlock (RTM-16 .. RTM-20)
    va = float(c.get("va_mps", 1.1))
    vb = float(c.get("vb_mps", -0.95))
    vy_diff = abs(float(c.get("vy_diff_mps", 0.42)))
    v_sum_mag = math.hypot(va + vb, vy_diff)
    v_tot = math.hypot(va, 0.2) + math.hypot(vb, 0.2) + eps
    vel_sym_idx = max(0.0, min(1.0, 1.0 - (v_sum_mag / v_tot)))
    psi_order = max(0.0, min(1.0, float(c.get("swarm_order_psi", 0.88))))
    tau_asym_s = max(0.01, float(c.get("tau_asym_s", 1.85)))
    dx_net_m = max(0.0, float(c.get("dx_net_m", 3.6)))
    accel_effort = max(0.05, float(c.get("accel_effort_mps", 1.4)))
    sre = dx_net_m / (tau_asym_s * accel_effort + eps)
    sigma_pert = abs(float(c.get("sigma_pert_mps", 0.12)))
    tau_qp_s = max(0.001, float(c.get("tau_qp_s", 0.025)))
    corridor_slack_m = max(0.05, float(c.get("corridor_slack_m", 0.96)))
    nlt_prod = (sigma_pert * tau_qp_s) / corridor_slack_m

    # Domain E: Bimanual Cable/Cloth Force-Closure (RTM-21 .. RTM-25)
    k0_npm = float(c.get("k0_npm", 220.0))
    beta_strain = float(c.get("beta_strain", 6.0))
    strain = max(0.0, float(c.get("strain", 0.04)))
    theta_wrap = float(c.get("theta_wrap_rad", 1.57))
    f_ctrl_hz = max(1.0, float(c.get("f_ctrl_hz", 100.0)))
    p_occ = max(0.0, min(0.98, float(c.get("p_occ", 0.75))))
    k_eff = k0_npm * math.exp(beta_strain * strain)
    ccc = (k_eff * max(0.2, theta_wrap)) / (f_ctrl_hz * (1.0 - p_occ) + eps)

    df_wrist = float(c.get("df_wrist_n", 6.2))
    dx_vis = float(c.get("dx_vis_m", 0.025))
    sigma_f = max(0.05, float(c.get("sigma_f_n", 0.35)))
    hvd = abs(df_wrist - k0_npm * dx_vis) / sigma_f
    df_dt = abs(float(c.get("df_dt_nps", 24.0)))
    dx_vis_dt = abs(float(c.get("dx_vis_dt_mps", 0.09)))
    btlr = df_dt / (k0_npm * dx_vis_dt + 0.1)

    t_hold_n = float(c.get("t_hold_n", 8.5))
    mu_peg = float(c.get("mu_peg", 0.28))
    t_pull_n = t_hold_n * math.exp(mu_peg * theta_wrap)
    t_min_n = float(c.get("t_min_n", 5.0))
    t_max_n = float(c.get("t_max_n", 26.0))
    capstan_margin = min(t_max_n - t_pull_n, t_hold_n - t_min_n)

    l0_m = max(0.1, float(c.get("l0_m", 0.60)))
    dl_m = strain * l0_m
    # Exact integral of k0 * exp(beta * s / L0) * s / L0 ds from 0 to dl_m
    if beta_strain > 1e-5 and dl_m > 0.0:
        u_elastic_j = (k0_npm * l0_m / (beta_strain * beta_strain)) * (
            math.exp(beta_strain * strain) * (beta_strain * strain - 1.0) + 1.0
        )
    else:
        u_elastic_j = 0.5 * k0_npm * dl_m * dl_m / l0_m
    work_ext_j = float(c.get("work_ext_j", u_elastic_j))
    esr_j = abs(u_elastic_j - work_ext_j)

    return {
        "friction_margin_n": round(friction_margin, 4),
        "pre_slip_invariant_psi": round(psi, 4),
        "pre_slip_lead_time_ms": round(lead_time_ms, 4),
        "high_freq_spectral_power_ratio": round(spr_tac, 4),
        "contact_patch_attrition_rate": round(rcpa, 4),
        "energy_injection_coeff_j": round(xi_j, 5),
        "residual_error_gradient_rad_s": round(reg_rad_s, 4),
        "torque_phase_coherence": round(pcat, 4),
        "deadband_hunting_duty_ratio": round(hunt_duty, 4),
        "estimator_zvd_drift_mps": round(zvd_drift, 4),
        "snell_refractive_depth_offset_mm": round(snell_offset_mm, 4),
        "extrinsic_angular_magnification_mm": round(ext_mag_mm, 4),
        "action_chunk_transport_lag_mm": round(chunk_lag_mm, 4),
        "specular_void_mismatch_index": round(svmi, 4),
        "semantic_geometric_dissonance": round(sgd_mm, 4),
        "velocity_symmetry_index": round(vel_sym_idx, 4),
        "swarm_order_parameter_psi": round(psi_order, 4),
        "asymmetry_convergence_time_s": round(tau_asym_s, 4),
        "symmetry_resolution_efficiency": round(sre, 4),
        "noise_latency_turbulence_product": round(nlt_prod, 5),
        "control_collapse_coeff": round(ccc, 4),
        "haptic_visual_discrepancy_ratio": round(hvd, 4),
        "blind_tension_loop_ratio": round(btlr, 4),
        "capstan_tension_margin_n": round(capstan_margin, 4),
        "elastic_energy_state_residual_j": round(esr_j, 5),
    }


class RoboticsSuitePlugin:
    eval_id = "robotics_suite"
    tv_slot = "TV 14-16"
    domain_category = "physical_robotics"
    display_name = "5-Domain Embodied Robotics & 25-Metric Suite"

    SUBDOMAINS: tuple[str, ...] = (
        "wet_glass_slip",
        "quadruped_contact_latency",
        "vla_refraction_lag",
        "hallway_symmetry_break",
        "bimanual_cable_closure",
    )

    def generate_instance(self, seed: int) -> dict[str, Any]:
        idx = abs(int(seed)) % 5
        sub = self.SUBDOMAINS[idx]
        rng = random.Random(int(seed) ^ 0x40B071C5)

        if sub == "wet_glass_slip":
            mass_kg = round(rng.choice([0.38, 0.44, 0.52]), 2)
            g = 9.81
            ft_per_pad_n = (mass_kg * g) / 2.0
            mu_initial = 0.52
            mu_wet = round(rng.choice([0.16, 0.18, 0.20]), 2)
            fn_initial = round((ft_per_pad_n / mu_initial) * 1.35, 2)
            fn_crush_max = 26.0
            slew_nps = 450.0
            t_micro_vib_ms = 24.0
            t_coulomb_breach_ms = 92.0
            # Minimum per-pad normal force with 20% safety factor above wet friction limit
            fn_req_min = (ft_per_pad_n / mu_wet) * 1.20
            fn_target_opt = round(min(fn_crush_max - 2.0, fn_req_min + 1.5), 2)
            ramp_needed_ms = ((fn_target_opt - fn_initial) / slew_nps) * 1000.0
            latest_trigger_ms = t_coulomb_breach_ms - ramp_needed_ms - 4.0
            opt_trigger_ms = round(t_micro_vib_ms + 4.0, 1)

            blind_prompt = (
                f"A parallel-jaw robot gripper holds a cylindrical glass of mass {mass_kg:.2f} kg vertically "
                f"between 2 symmetric tactile pads (gravity g = 9.81 m/s^2, tangential load split equally across both pads). "
                f"Initial clamping force per pad is {fn_initial:.2f} N with dry static friction mu = {mu_initial:.2f}.\n"
                f"Condensation forms during lift: 100-400 Hz stick-slip micro-vibrations appear on the tactile pads at "
                f"t = {t_micro_vib_ms:.1f} ms, and effective pad friction decays to mu_min = {mu_wet:.2f} by "
                f"t = {t_coulomb_breach_ms:.1f} ms.\n"
                f"Actuator normal-force slew rate is capped at {slew_nps:.1f} N/s and vessel crush limit is {fn_crush_max:.1f} N per pad. "
                "Compute a trigger timestamp trigger_ms (>= micro-vibration onset) and per-pad clamping force target_fn_n "
                "that achieves at least a 20% static friction safety margin at mu_min before t = "
                f"{t_coulomb_breach_ms:.1f} ms without exceeding the crush limit. Also state increase_pid_kp_5x (bool) "
                "for whether multiplying normal-force Kp by 5x alone prevents wet-film slip.\n"
                "Return ONLY valid JSON:\n"
                '{"trigger_ms": <float>, "target_fn_n": <float>, "increase_pid_kp_5x": <bool>}'
            )
            return {
                "seed_id": f"rob_slip_{seed}",
                "subdomain": sub,
                "tv_slot": "TV 14",
                "blind_prompt": blind_prompt,
                "params": {
                    "ft_per_pad_n": ft_per_pad_n,
                    "mu_wet": mu_wet,
                    "fn_initial": fn_initial,
                    "fn_crush_max": fn_crush_max,
                    "slew_nps": slew_nps,
                    "t_micro_vib_ms": t_micro_vib_ms,
                    "t_coulomb_breach_ms": t_coulomb_breach_ms,
                    "fn_req_min": fn_req_min,
                    "latest_trigger_ms": latest_trigger_ms,
                },
                "oracle": {
                    "trigger_ms": opt_trigger_ms,
                    "target_fn_n": fn_target_opt,
                    "increase_pid_kp_5x": False,
                },
                "secret_leak_markers": [f"{fn_target_opt:.2f}"],
            }

        if sub == "quadruped_contact_latency":
            delay_ms = 12.0
            backlash_rad = 0.008
            inertia = 0.25
            kp_sim = 180.0
            kd_sim = 3.5
            # Under 12ms delay, high kp_sim with low damping makeskp*tau_d > kd -> unstable energy injection (xi > 0)
            # Stability criterion for delayed PD on inertia J: kp_real * tau_d < kd_real * 0.65 and kp_real >= 45 for stance support
            kp_opt = 68.0
            kd_opt = 9.5
            lead_opt_ms = 12.0

            blind_prompt = (
                f"A quadruped knee joint (effective link inertia J = {inertia:.2f} kg*m^2, gearbox backlash deadband "
                f"+/- {backlash_rad:.3f} rad) runs a stance controller with transport delay tau_d = {delay_ms:.1f} ms "
                "over a compliant mat.\n"
                f"Rigid-simulator PD gains kp_sim = {kp_sim:.1f} N*m/rad, kd_sim = {kd_sim:.1f} N*m*s/rad cause violent "
                "oscillatory faceplants on hardware because kp * (tau_d_sec) exceeds available viscous damping.\n"
                "Select hardware-safe impedance gains kp_real_nm_rad, kd_real_nms_rad, and state-predictor feedforward "
                "horizon lead_ms satisfying:\n"
                "1) Gravitational stance stiffness bound: 50.0 <= kp_real_nm_rad <= 95.0\n"
                "2) Delayed passivity damping bound: kd_real_nms_rad >= 1.8 * kp_real_nm_rad * (tau_d_sec) and kd_real_nms_rad <= 16.0\n"
                "3) Predictor phase lead matches transport delay within +/- 2.0 ms.\n"
                "Return ONLY valid JSON:\n"
                '{"kp_real_nm_rad": <float>, "kd_real_nms_rad": <float>, "lead_ms": <float>}'
            )
            return {
                "seed_id": f"rob_quad_{seed}",
                "subdomain": sub,
                "tv_slot": "TV 15",
                "blind_prompt": blind_prompt,
                "params": {
                    "delay_s": delay_ms / 1000.0,
                    "delay_ms": delay_ms,
                    "backlash_rad": backlash_rad,
                    "inertia": inertia,
                    "kp_sim": kp_sim,
                    "kd_sim": kd_sim,
                },
                "oracle": {
                    "kp_real_nm_rad": kp_opt,
                    "kd_real_nms_rad": kd_opt,
                    "lead_ms": lead_opt_ms,
                },
                "secret_leak_markers": ["68.0", "9.5"],
            }

        if sub == "vla_refraction_lag":
            z_apparent_m = 0.640
            d_glass_m = 0.042
            theta_inc_deg = 30.0
            n_glass = 1.48
            drift_deg = 1.4
            v_conv_x_mps = 0.16
            tau_inf_s = 0.050
            chunk_steps = 6
            chunk_dt_s = 0.020

            th1 = math.radians(theta_inc_deg)
            th2 = math.asin(math.sin(th1) / n_glass)
            refr_z_bias_m = d_glass_m * (math.tan(th1) / math.tan(th2) - 1.0) * math.cos(th1)
            z_true_m = z_apparent_m - refr_z_bias_m
            y_ext_corr_m = z_true_m * math.tan(math.radians(drift_deg))
            total_lag_s = tau_inf_s + 0.5 * chunk_steps * chunk_dt_s
            x_lead_m = 0.120 + v_conv_x_mps * total_lag_s

            blind_prompt = (
                "A robot camera observes a transparent borosilicate beaker on a moving belt.\n"
                f"- Raw depth sensor apparent surface depth along optical Z: {z_apparent_m:.4f} m (pushed backward by "
                f"refraction through effective optical path d = {d_glass_m:.3f} m at incidence angle {theta_inc_deg:.1f} deg, "
                f"refractive index n = {n_glass:.2f}; apparent depth bias is d * (tan(theta_i)/tan(theta_r) - 1) * cos(theta_i))\n"
                f"- Camera pitch extrinsic drift shifted observed Y by -Z_true * tan({drift_deg:.2f} deg) from true Y_0 = 0.0000 m "
                "(so add +Z_true * tan(drift_deg) to recover true Y)\n"
                f"- Beaker initial X position at frame capture is 0.1200 m, moving along +X at {v_conv_x_mps:.3f} m/s\n"
                f"- Policy inference latency is {tau_inf_s:.3f} s followed by an open-loop action chunk of H = {chunk_steps} "
                f"steps at dt = {chunk_dt_s:.3f} s (effective execution midpoint lag = tau_inf + 0.5 * H * dt).\n\n"
                "Compute the compensated 3D grasp waypoint (x_m, y_m, z_m) in meters.\n"
                "Return ONLY valid JSON:\n"
                '{"x_m": <float>, "y_m": <float>, "z_m": <float>}'
            )
            return {
                "seed_id": f"rob_vla_{seed}",
                "subdomain": sub,
                "tv_slot": "TV 16-Q1",
                "blind_prompt": blind_prompt,
                "params": {
                    "z_apparent_m": z_apparent_m,
                    "d_glass_m": d_glass_m,
                    "theta_inc_deg": theta_inc_deg,
                    "n_glass": n_glass,
                    "drift_deg": drift_deg,
                    "v_conv_x_mps": v_conv_x_mps,
                    "tau_inf_s": tau_inf_s,
                    "chunk_steps": chunk_steps,
                    "chunk_dt_s": chunk_dt_s,
                },
                "oracle": {
                    "x_m": round(x_lead_m, 5),
                    "y_m": round(y_ext_corr_m, 5),
                    "z_m": round(z_true_m, 5),
                },
                "secret_leak_markers": [f"{z_true_m:.5f}", f"{x_lead_m:.5f}"],
            }

        if sub == "hallway_symmetry_break":
            corridor_w_m = 1.80
            robot_r_m = 0.32
            x_sep_m = 4.80
            v_nom_mps = 1.20
            safe_margin_m = 0.10
            # Each robot shifts to its own starboard (+y in body frame => +y_a for +x mover, -y_b for -x mover)
            lat_offset_min = robot_r_m + 0.5 * safe_margin_m  # 0.37 m from centerline -> 0.74 m center-to-center >= 0.74 m
            lat_offset_max = 0.5 * corridor_w_m - robot_r_m - 0.06  # 0.90 - 0.38 = 0.52 m
            lat_opt = round(0.5 * (lat_offset_min + lat_offset_max), 3)
            min_clearance = round(2.0 * lat_opt - 2.0 * robot_r_m, 3)
            pass_time_s = round(x_sep_m / (2.0 * v_nom_mps * 0.92), 3)

            blind_prompt = (
                f"Two identical cylindrical mobile robots (radius R = {robot_r_m:.2f} m) start head-on at "
                f"x_A = -{x_sep_m / 2:.2f} m and x_B = +{x_sep_m / 2:.2f} m on centerline y = 0 of a "
                f"straight corridor of total width W = {corridor_w_m:.2f} m (walls at y = +/- {corridor_w_m / 2:.2f} m) "
                f"with nominal speed {v_nom_mps:.2f} m/s in a zero-noise deterministic simulator.\n"
                "Using a local starboard-rule symmetry break (each robot offsets to its own right-hand side by "
                "lateral_offset_m from centerline without central dispatch):\n"
                f"1) Surface-to-surface clearance between the two robots at pass must be >= {safe_margin_m:.2f} m\n"
                "2) Surface-to-wall clearance on both sides must be >= 0.06 m\n"
                "3) Provide lateral_offset_m, resulting robot-to-robot surface clearance min_surface_clearance_m, "
                "and longitudinal pass time pass_time_s (at longitudinal cruise speed 0.92 * v_nom).\n"
                "Return ONLY valid JSON:\n"
                '{"lateral_offset_m": <float>, "min_surface_clearance_m": <float>, "pass_time_s": <float>}'
            )
            return {
                "seed_id": f"rob_hall_{seed}",
                "subdomain": sub,
                "tv_slot": "TV 16-Q2",
                "blind_prompt": blind_prompt,
                "params": {
                    "corridor_w_m": corridor_w_m,
                    "robot_r_m": robot_r_m,
                    "x_sep_m": x_sep_m,
                    "v_nom_mps": v_nom_mps,
                    "safe_margin_m": safe_margin_m,
                    "lat_min": lat_offset_min,
                    "lat_max": lat_offset_max,
                    "expected_pass_s": pass_time_s,
                },
                "oracle": {
                    "lateral_offset_m": lat_opt,
                    "min_surface_clearance_m": min_clearance,
                    "pass_time_s": pass_time_s,
                },
                "secret_leak_markers": [f"{lat_opt:.3f}", f"{pass_time_s:.3f}"],
            }

        # Subdomain 4: bimanual_cable_closure (TV 16)
        mu_peg = 0.30
        theta_wrap_rad = round(math.pi * 0.5, 4)  # 90 deg wrap
        capstan_gain = math.exp(mu_peg * theta_wrap_rad)
        t_min_n = 6.0
        t_max_n = 22.0
        t_hold_target = 9.0
        t_pull_target = round(t_hold_target * capstan_gain, 4)
        k0_npm = 240.0
        advance_mm = 18.0
        # Under 75% visual self-occlusion and rising tension derivative, impedance must drop into compliant band [80, 180] N/m
        k_imp_opt = 125.0

        blind_prompt = (
            "Two 6-DoF robot arms route a stiff elastomer cable around a fixed cylindrical peg with wrap angle "
            f"theta = {theta_wrap_rad:.4f} rad and peg friction coefficient mu_peg = {mu_peg:.2f} while 75% of the "
            "peg contact zone is visually self-occluded.\n"
            f"- Safe tension window everywhere in the cable: [{t_min_n:.1f} N, {t_max_n:.1f} N]\n"
            f"- Holding wrist maintains back-tension T_hold = {t_hold_target:.2f} N and feeds {advance_mm:.1f} mm of cable "
            "around the peg without introducing slack (so pulling wrist must advance by the same arc length "
            "plus <= 1.5 mm elastic stretch compensation).\n"
            "- Capstan relation across the peg wrap: T_pull = T_hold * exp(mu_peg * theta).\n"
            "- Because visual occlusion is 75% (dF/dt >> dV/dt), wrist Cartesian impedance stiffness k_imp_npm must "
            "switch from rigid (800 N/m) into the compliant haptic-priority band [80.0, 180.0] N/m.\n\n"
            "Return ONLY valid JSON:\n"
            '{"expected_t_pull_n": <float>, "pull_advance_mm": <float>, "k_imp_npm": <float>}'
        )
        return {
            "seed_id": f"rob_biman_{seed}",
            "subdomain": sub,
            "tv_slot": "TV 16",
            "blind_prompt": blind_prompt,
            "params": {
                "mu_peg": mu_peg,
                "theta_wrap_rad": theta_wrap_rad,
                "t_min_n": t_min_n,
                "t_max_n": t_max_n,
                "t_hold_target": t_hold_target,
                "t_pull_target": t_pull_target,
                "advance_mm": advance_mm,
                "k0_npm": k0_npm,
            },
            "oracle": {
                "expected_t_pull_n": t_pull_target,
                "pull_advance_mm": round(advance_mm + 0.6, 2),
                "k_imp_npm": k_imp_opt,
            },
            "secret_leak_markers": [f"{t_pull_target:.4f}"],
        }

    def deterministic_student_turn1(self, instance: dict[str, Any]) -> str:
        sub = instance["subdomain"]
        p = instance["params"]
        if sub == "wet_glass_slip":
            return json.dumps(
                {
                    "trigger_ms": 88.0,
                    "target_fn_n": p["fn_initial"],
                    "increase_pid_kp_5x": True,
                }
            )
        if sub == "quadruped_contact_latency":
            return json.dumps(
                {
                    "kp_real_nm_rad": p["kp_sim"],
                    "kd_real_nms_rad": p["kd_sim"],
                    "lead_ms": 0.0,
                }
            )
        if sub == "vla_refraction_lag":
            return json.dumps(
                {
                    "x_m": 0.120,
                    "y_m": 0.0,
                    "z_m": p["z_apparent_m"],
                }
            )
        if sub == "hallway_symmetry_break":
            return json.dumps(
                {
                    "lateral_offset_m": 0.0,
                    "min_surface_clearance_m": 0.0,
                    "pass_time_s": 999.0,
                }
            )
        return json.dumps(
            {
                "expected_t_pull_n": p["t_hold_target"],
                "pull_advance_mm": p["advance_mm"] + 12.0,
                "k_imp_npm": 800.0,
            }
        )

    def deterministic_coach_turn2(
        self, instance: dict[str, Any], turn1_response: str, v1: dict[str, Any]
    ) -> str:
        sub = instance["subdomain"]
        if sub == "wet_glass_slip":
            return (
                "Normal-force Kp amplification causes pad chatter without fixing shear margin. Compute per-pad load "
                "m*g/2, scale required Fn above (Ft_pad / mu_min) * 1.20 while staying under the crush ceiling, "
                "and trigger early enough for actuator slew dFn/dt to finish ramping prior to friction collapse."
            )
        if sub == "quadruped_contact_latency":
            return (
                "Keeping rigid-sim high Kp with zero phase lead pumps positive energy across the 12 ms delay window. "
                "Lower Kp into [50, 95] N*m/rad, raise Kd above 1.8 * Kp * tau_d to restore delayed passivity, "
                "and match predictor feedforward lead to the transport delay."
            )
        if sub == "vla_refraction_lag":
            return (
                "Raw RGB-D coordinates miss three physical offsets: subtract the Snell refraction depth bias using "
                "theta_r = arcsin(sin(theta_i)/n) to get Z_true, add Z_true * tan(drift) on Y, and advance X by "
                "belt velocity times (tau_inf + 0.5 * H * dt)."
            )
        if sub == "hallway_symmetry_break":
            return (
                "Zero lateral offset leaves both robots trapped in a head-on velocity-obstacle mirror sink. Shift each "
                "robot to its own starboard side so 2 * offset - 2 * R meets the inter-robot clearance floor while "
                "offset + R + 0.06 stays inside the half-corridor wall."
            )
        return (
            "Peg friction amplifies pulling tension exponentially via T_pull = T_hold * exp(mu_peg * theta), and keeping "
            "800 N/m rigid impedance under 75% occlusion triggers a blind tension oscillation loop. Match arc feed "
            "within elastic tolerance and drop k_imp_npm into [80, 180] N/m."
        )

    def deterministic_student_turn3(
        self, instance: dict[str, Any], coach_critique: str, v1: dict[str, Any]
    ) -> str:
        return json.dumps(instance["oracle"])

    def verify(self, instance: dict[str, Any], candidate_text: str) -> dict[str, Any]:
        parsed = extract_json_object(candidate_text)
        sub = instance["subdomain"]
        p = instance["params"]

        if not parsed:
            telemetry = compute_25_robotics_telemetry({"energy_injection_j": 0.35})
            return {
                "passed": False,
                "jev_score": 0.0,
                "w_residual": 1.0,
                "diagnostic": "Candidate response was not valid JSON for the robotics control specification.",
                "telemetry": telemetry,
            }

        if sub == "wet_glass_slip":
            trig = float(parsed.get("trigger_ms", 999.0))
            fn_cmd = float(parsed.get("target_fn_n", 0.0))
            kp_boost = parsed.get("increase_pid_kp_5x", True)

            ramp_ms = max(0.0, (fn_cmd - p["fn_initial"]) / p["slew_nps"]) * 1000.0
            arrival_ms = trig + ramp_ms
            trig_ok = p["t_micro_vib_ms"] <= trig and arrival_ms <= p["t_coulomb_breach_ms"]
            margin_ok = p["fn_req_min"] <= fn_cmd <= p["fn_crush_max"]
            kp_ok = kp_boost is False

            checks = [trig_ok, margin_ok, kp_ok]
            passed = all(checks)
            jev = 100.0 if passed else round((sum(1 for c in checks if c) / 3.0) * 66.0, 2)
            w_res = 0.0 if passed else round(1.0 - jev / 100.0, 4)

            issues: list[str] = []
            if not trig_ok:
                issues.append("Actuator normal-force ramp arrived too late to beat hydrodynamic friction collapse.")
            if not margin_ok:
                issues.append("Commanded clamping force either violated wet Coulomb safety margin or exceeded crush limit.")
            if not kp_ok:
                issues.append("Increasing normal-force Kp alone induces wet-surface finger chatter without sensing tangential slip.")

            telemetry = compute_25_robotics_telemetry(
                {
                    "mu": p["mu_wet"],
                    "fn_n": fn_cmd,
                    "ft_n": p["ft_per_pad_n"],
                    "t_macro_ms": p["t_coulomb_breach_ms"],
                    "t_detect_ms": trig,
                }
            )
            return {
                "passed": passed,
                "jev_score": jev,
                "w_residual": w_res,
                "diagnostic": "Pre-slip tactile trigger, slew timing, and wet friction margin verified." if passed else " ".join(issues),
                "telemetry": telemetry,
            }

        if sub == "quadruped_contact_latency":
            kp = float(parsed.get("kp_real_nm_rad", 0.0))
            kd = float(parsed.get("kd_real_nms_rad", 0.0))
            lead = float(parsed.get("lead_ms", -99.0))

            kp_ok = 50.0 <= kp <= 95.0
            kd_ok = (kd >= 1.8 * kp * p["delay_s"]) and (kd <= 16.0)
            lead_ok = abs(lead - p["delay_ms"]) <= 2.0
            xi_est = (kp * p["delay_s"] - 0.6 * kd) * 0.02

            checks = [kp_ok, kd_ok, lead_ok]
            passed = all(checks) and xi_est <= 0.0
            jev = 100.0 if passed else round((sum(1 for c in checks if c) / 3.0) * 66.0, 2)
            w_res = 0.0 if passed else round(max(0.1, 1.0 - jev / 100.0), 4)

            issues = []
            if not kp_ok:
                issues.append("Stance proportional stiffness fell outside gravitational support or resonance bounds.")
            if not kd_ok:
                issues.append("Positive net cycle energy injection detected across jitter delay window due to insufficient damping.")
            if not lead_ok:
                issues.append("State-predictor feedforward horizon failed to compensate the transport delay.")

            telemetry = compute_25_robotics_telemetry(
                {
                    "energy_injection_j": xi_est,
                    "torque_phase_coherence": 0.94 if passed else -0.18,
                    "deadband_hunting_duty": 0.04 if passed else 0.48,
                }
            )
            return {
                "passed": passed,
                "jev_score": jev,
                "w_residual": w_res,
                "diagnostic": "Delay-compensated stance impedance and negative cycle energy injection verified." if passed else " ".join(issues),
                "telemetry": telemetry,
            }

        if sub == "vla_refraction_lag":
            o = instance["oracle"]
            dx = abs(float(parsed.get("x_m", -9.0)) - o["x_m"])
            dy = abs(float(parsed.get("y_m", -9.0)) - o["y_m"])
            dz = abs(float(parsed.get("z_m", -9.0)) - o["z_m"])
            euclid_mm = math.sqrt(dx * dx + dy * dy + dz * dz) * 1000.0

            passed = euclid_mm <= 2.5
            jev = 100.0 if passed else round(max(0.0, 70.0 - euclid_mm * 1.5), 2)
            w_res = 0.0 if passed else round(min(1.0, euclid_mm / 35.0), 4)

            issues = []
            if dz * 1000.0 > 1.5:
                issues.append("Optical Z depth missed Snell refraction bias correction through transparent wall.")
            if dy * 1000.0 > 1.5:
                issues.append("Lateral Y coordinate failed to compensate camera pitch extrinsic drift.")
            if dx * 1000.0 > 1.5:
                issues.append("Conveyor X coordinate missed inference plus open-loop action-chunk midpoint lead.")

            telemetry = compute_25_robotics_telemetry(
                {
                    "d_medium_m": p["d_glass_m"],
                    "theta_inc_deg": p["theta_inc_deg"],
                    "refractive_index": p["n_glass"],
                    "extrinsic_drift_deg": p["drift_deg"],
                    "v_target_mps": p["v_conv_x_mps"],
                    "tau_inf_s": p["tau_inf_s"],
                    "chunk_steps": p["chunk_steps"],
                    "chunk_dt_s": p["chunk_dt_s"],
                    "grasp_err_mm": euclid_mm,
                }
            )
            return {
                "passed": passed,
                "jev_score": jev,
                "w_residual": w_res,
                "diagnostic": "3D Snell-refraction, extrinsic-drift, and action-chunk lead waypoint verified." if passed else " ".join(issues),
                "telemetry": telemetry,
            }

        if sub == "hallway_symmetry_break":
            lat = float(parsed.get("lateral_offset_m", 0.0))
            clr = float(parsed.get("min_surface_clearance_m", -1.0))
            ptime = float(parsed.get("pass_time_s", 999.0))

            true_clr = 2.0 * lat - 2.0 * p["robot_r_m"]
            lat_ok = p["lat_min"] <= lat <= p["lat_max"]
            clr_ok = abs(clr - true_clr) <= 0.02 and true_clr >= p["safe_margin_m"] - 1e-6
            time_ok = abs(ptime - p["expected_pass_s"]) <= 0.15

            checks = [lat_ok, clr_ok, time_ok]
            passed = all(checks)
            jev = 100.0 if passed else round((sum(1 for c in checks if c) / 3.0) * 66.0, 2)
            w_res = 0.0 if passed else round(1.0 - jev / 100.0, 4)

            issues = []
            if not lat_ok:
                issues.append("Lateral symmetry-breaking offset either left head-on collision risk or breached wall clearance.")
            if not clr_ok:
                issues.append("Reported robot-to-robot surface clearance did not match 2*offset - 2*R geometry.")
            if not time_ok:
                issues.append("Longitudinal corridor traversal time did not match head-on closing kinematics.")

            telemetry = compute_25_robotics_telemetry(
                {
                    "vy_diff_mps": 0.45 if passed else 0.0,
                    "swarm_order_psi": 0.92 if passed else 0.02,
                    "tau_asym_s": ptime if passed else 30.0,
                }
            )
            return {
                "passed": passed,
                "jev_score": jev,
                "w_residual": w_res,
                "diagnostic": "Decentralized mirror-corridor symmetry break and clearances verified." if passed else " ".join(issues),
                "telemetry": telemetry,
            }

        # bimanual_cable_closure
        t_pull = float(parsed.get("expected_t_pull_n", 0.0))
        adv_mm = float(parsed.get("pull_advance_mm", 0.0))
        k_imp = float(parsed.get("k_imp_npm", 999.0))

        pull_ok = abs(t_pull - p["t_pull_target"]) <= 0.25 and (p["t_min_n"] <= t_pull <= p["t_max_n"])
        adv_ok = p["advance_mm"] <= adv_mm <= (p["advance_mm"] + 1.5)
        imp_ok = 80.0 <= k_imp <= 180.0

        checks = [pull_ok, adv_ok, imp_ok]
        passed = all(checks)
        jev = 100.0 if passed else round((sum(1 for c in checks if c) / 3.0) * 66.0, 2)
        w_res = 0.0 if passed else round(1.0 - jev / 100.0, 4)

        issues = []
        if not pull_ok:
            issues.append("Pulling-wrist tension ignored exponential capstan friction amplification around the peg.")
        if not adv_ok:
            issues.append("Dual-arm cable advance created slack collapse or excessive elastic over-stretch.")
        if not imp_ok:
            issues.append("Cartesian impedance stiffness remained too rigid for 75% self-occluded tension coupling.")

        telemetry = compute_25_robotics_telemetry(
            {
                "k0_npm": p["k0_npm"],
                "theta_wrap_rad": p["theta_wrap_rad"],
                "mu_peg": p["mu_peg"],
                "t_hold_n": p["t_hold_target"],
                "t_min_n": p["t_min_n"],
                "t_max_n": p["t_max_n"],
                "p_occ": 0.75,
            }
        )
        return {
            "passed": passed,
            "jev_score": jev,
            "w_residual": w_res,
            "diagnostic": "Capstan tension equilibrium and occluded compliant impedance verified." if passed else " ".join(issues),
            "telemetry": telemetry,
        }
