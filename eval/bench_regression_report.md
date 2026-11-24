# M5 regression gate report

Generated: 2026-11-24T01:11:52

Baseline tasks: 45  Current tasks: 45

Current accuracy: 45/45 (baseline 45/45)

Status: CLEAN (1 latency warning(s), no failures).

## Latency warnings (non-failing)
- **g13_unit_convert_mile_km**: latency 1.61x baseline (1.0 vs 0.6 ms) >= 1.5x

## Per-task results
| task | category | ok | elapsed_ms | out_chars | baseline_ok | baseline_ms |
|---|---|:---:|---:|---:|---:|---:|
| g1_solve_linear | general | yes | 49.67 | 6 | yes | 46.68 |
| g2_solve_quadratic | general | yes | 126.03 | 13 | yes | 127.54 |
| g3_solve_system | general | yes | 11.26 | 12 | yes | 10.28 |
| g4_diff | general | yes | 4.3 | 10 | yes | 4.15 |
| g5_integrate | general | yes | 33.36 | 7 | yes | 34.48 |
| g6_evaluate | general | yes | 1.24 | 13 | yes | 1.28 |
| g7_factor | general | yes | 2.4 | 17 | yes | 2.13 |
| g8_simplify_pythag | general | yes | 29.9 | 1 | yes | 25.38 |
| g9_simplify_ratio | general | yes | 10.95 | 5 | yes | 10.89 |
| g10_expand | general | yes | 1.33 | 23 | yes | 2.02 |
| g11_limit | general | yes | 1.8 | 1 | yes | 3.03 |
| g12_ode | general | yes | 28.46 | 20 | yes | 28.06 |
| g13_unit_convert_mile_km | general | yes | 0.98 | 17 | yes | 0.61 |
| g14_unit_convert_inch_cm | general | yes | 0.39 | 15 | yes | 0.32 |
| g15_unit_convert_string | general | yes | 0.38 | 16 | yes | 0.36 |
| g16_unit_verify_volt | general | yes | 0.34 | 47 | yes | 0.43 |
| g17_unit_verify_mismatch | general | yes | 0.33 | 141 | yes | 0.55 |
| e1_polar_to_rect | ee | yes | 0.02 | 74 | yes | 0.03 |
| e2_rect_to_polar_34 | ee | yes | 0.01 | 85 | yes | 0.02 |
| e3_rect_to_polar_43 | ee | yes | 0.01 | 85 | yes | 0.01 |
| e4_impedance_R_only | ee | yes | 0.02 | 320 | yes | 0.03 |
| e5_impedance_RL | ee | yes | 0.02 | 413 | yes | 0.03 |
| e6_power_unity | ee | yes | 0.02 | 256 | yes | 0.04 |
| e7_power_lagging | ee | yes | 0.02 | 292 | yes | 0.03 |
| e8_pf_correction | ee | yes | 0.02 | 175 | yes | 0.03 |
| e9_resonance | ee | yes | 0.01 | 199 | yes | 0.01 |
| e10_decibel | ee | yes | 0.01 | 74 | yes | 0.01 |
| e11_rc_step_early | ee | yes | 0.01 | 158 | yes | 0.01 |
| e12_rc_step_late | ee | yes | 0.01 | 158 | yes | 0.01 |
| e13_rc_charge_time | ee | yes | 0.01 | 91 | yes | 0.01 |
| e14_simulate_rc | ee | yes | 0.62 | 8367 | yes | 0.7 |
| e15_rc_steady_state | ee | yes | 0.02 | 236 | yes | 0.03 |
| e16_simulate_rl | ee | yes | 0.51 | 5506 | yes | 0.51 |
| e17_nodal_solve | ee | yes | 55.94 | 768 | yes | 45.45 |
| e18_superposition | ee | yes | 42.87 | 452 | yes | 37.79 |
| e19_thevenin | ee | yes | 70.07 | 358 | yes | 58.44 |
| e20_plot_sine | ee | yes | 788.47 | 136 | yes | 806.55 |
| e21_plot_rectified | ee | yes | 181.07 | 140 | yes | 193.58 |
| s1_parse_syllabus | study | yes | 0.13 | 83 | yes | 0.15 |
| s2_build_schedule | study | yes | 0.09 | 1062 | yes | 0.11 |
| s3_weak_topic_schedule | study | yes | 0.03 | 545 | yes | 0.03 |
| s4_adapt_schedule | study | yes | 0.04 | 126 | yes | 0.04 |
| s5_parse_unnumbered | study | yes | 0.01 | 61 | yes | 0.01 |
| s6_chunk_hyphen_repair | study | yes | 0.17 | 87 | yes | 0.17 |
| s7_chunk_drop_repeated_header | study | yes | 0.12 | 190 | yes | 0.12 |

output_chars is a character-count proxy for tokens (direct tool calls, no LLM)
