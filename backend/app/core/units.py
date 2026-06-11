"""投药量单位换算。

现场口径：
- 泵流量 pac2：dm³/min（即 L/min，PAC 药液体积流量）
- 药液浓度：kg/L（默认 0.294）
- 加药指标：kg/kt（每千吨水投加 PAC 质量），数值上等于 mg/L（1 kg/1000 m³ = 1 g/m³）

换算关系（flow 为处理水量 m³/h）：
    kg/kt = pump(L/min) × 60 × conc(kg/L) × 1000 / flow(m³/h)
"""

DEFAULT_PAC_CONCENTRATION_KG_PER_L = 0.294


def pump_rate_to_kg_per_kt(pump_rate_lpm: float, concentration_kg_per_l: float, flow_m3h: float) -> float:
    if flow_m3h <= 0:
        return 0.0
    mass_kg_per_h = pump_rate_lpm * 60.0 * concentration_kg_per_l
    return mass_kg_per_h * 1000.0 / flow_m3h


def kg_per_kt_to_pump_rate(dosage_kg_per_kt: float, concentration_kg_per_l: float, flow_m3h: float) -> float:
    if concentration_kg_per_l <= 0:
        return 0.0
    mass_kg_per_h = dosage_kg_per_kt * flow_m3h / 1000.0
    return mass_kg_per_h / concentration_kg_per_l / 60.0
