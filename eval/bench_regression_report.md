# M5 regression gate report

Generated: 2026-11-29T12:23:37

Baseline tasks: 45  Current tasks: 45

Current accuracy: 45/45 (baseline 45/45)

Status: REGRESSION DETECTED (7 failure(s)). GATE FAILED.

## Regressions (gate failures)
- **g1_solve_linear** (general): latency 6.47x baseline (301.8 vs 46.7 ms) >= 2.0x
- **g2_solve_quadratic** (general): latency 4.39x baseline (560.0 vs 127.5 ms) >= 2.0x
- **g4_diff** (general): latency 4.91x baseline (20.4 vs 4.2 ms) >= 2.0x
- **g5_integrate** (general): latency 2.30x baseline (79.4 vs 34.5 ms) >= 2.0x
- **e20_plot_sine** (ee): latency 7.58x baseline (6112.8 vs 806.5 ms) >= 2.0x
- **e21_plot_rectified** (ee): latency 14.14x baseline (2736.6 vs 193.6 ms) >= 2.0x
- **s5_parse_unnumbered** (study): latency 2.00x baseline (0.0 vs 0.0 ms) >= 2.0x

## Latency warnings (non-failing)
- **s4_adapt_schedule**: latency 1.75x baseline (0.1 vs 0.0 ms) >= 1.5x

## Per-task results
| task | category | ok | elapsed_ms | out_chars | baseline_ok | baseline_ms |
|---|---|:---:|---:|---:|---:|---:|
| g1_solve_linear | general | yes | 301.81 | 6 | yes | 46.68 |
| g2_solve_quadratic | general | yes | 559.98 | 13 | yes | 127.54 |
| g3_solve_system | general | yes | 11.21 | 12 | yes | 10.28 |
| g4_diff | general | yes | 20.37 | 10 | yes | 4.15 |
| g5_integrate | general | yes | 79.39 | 7 | yes | 34.48 |
| g6_evaluate | general | yes | 1.23 | 13 | yes | 1.28 |
| g7_factor | general | yes | 1.95 | 17 | yes | 2.13 |
| g8_simplify_pythag | general | yes | 26.15 | 1 | yes | 25.38 |
| g9_simplify_ratio | general | yes | 11.35 | 5 | yes | 10.89 |
| g10_expand | general | yes | 1.51 | 23 | yes | 2.02 |
| g11_limit | general | yes | 1.97 | 1 | yes | 3.03 |
| g12_ode | general | yes | 32.45 | 20 | yes | 28.06 |
| g13_unit_convert_mile_km | general | yes | 0.67 | 17 | yes | 0.61 |
| g14_unit_convert_inch_cm | general | yes | 0.37 | 15 | yes | 0.32 |
| g15_unit_convert_string | general | yes | 0.4 | 16 | yes | 0.36 |
| g16_unit_verify_volt | general | yes | 0.32 | 47 | yes | 0.43 |
| g17_unit_verify_mismatch | general | yes | 0.31 | 141 | yes | 0.55 |
| e1_polar_to_rect | ee | yes | 0.03 | 74 | yes | 0.03 |
| e2_rect_to_polar_34 | ee | yes | 0.02 | 85 | yes | 0.02 |
| e3_rect_to_polar_43 | ee | yes | 0.01 | 85 | yes | 0.01 |
| e4_impedance_R_only | ee | yes | 0.02 | 320 | yes | 0.03 |
| e5_impedance_RL | ee | yes | 0.02 | 413 | yes | 0.03 |
| e6_power_unity | ee | yes | 0.02 | 256 | yes | 0.04 |
| e7_power_lagging | ee | yes | 0.01 | 292 | yes | 0.03 |
| e8_pf_correction | ee | yes | 0.02 | 175 | yes | 0.03 |
| e9_resonance | ee | yes | 0.01 | 199 | yes | 0.01 |
| e10_decibel | ee | yes | 0.01 | 74 | yes | 0.01 |
| e11_rc_step_early | ee | yes | 0.01 | 158 | yes | 0.01 |
| e12_rc_step_late | ee | yes | 0.01 | 158 | yes | 0.01 |
| e13_rc_charge_time | ee | yes | 0.01 | 91 | yes | 0.01 |
| e14_simulate_rc | ee | yes | 0.57 | 8367 | yes | 0.7 |
| e15_rc_steady_state | ee | yes | 0.04 | 236 | yes | 0.03 |
| e16_simulate_rl | ee | yes | 0.51 | 5506 | yes | 0.51 |
| e17_nodal_solve | ee | yes | 50.85 | 768 | yes | 45.45 |
| e18_superposition | ee | yes | 38.87 | 452 | yes | 37.79 |
| e19_thevenin | ee | yes | 65.38 | 358 | yes | 58.44 |
| e20_plot_sine | ee | yes | 6112.81 | 136 | yes | 806.55 |
| e21_plot_rectified | ee | yes | 2736.62 | 140 | yes | 193.58 |
| s1_parse_syllabus | study | yes | 0.14 | 83 | yes | 0.15 |
| s2_build_schedule | study | yes | 0.11 | 1062 | yes | 0.11 |
| s3_weak_topic_schedule | study | yes | 0.03 | 545 | yes | 0.03 |
| s4_adapt_schedule | study | yes | 0.07 | 126 | yes | 0.04 |
| s5_parse_unnumbered | study | yes | 0.02 | 61 | yes | 0.01 |
| s6_chunk_hyphen_repair | study | yes | 0.18 | 87 | yes | 0.17 |
| s7_chunk_drop_repeated_header | study | yes | 0.13 | 190 | yes | 0.12 |

output_chars is a character-count proxy for tokens (direct tool calls, no LLM)
