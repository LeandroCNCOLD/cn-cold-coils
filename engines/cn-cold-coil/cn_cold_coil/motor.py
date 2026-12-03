"""Balanço de massa e energia de um circuito DX com condensação a ar."""

from functools import lru_cache
from math import isfinite, log, pi, sqrt, tanh

from CoolProp.CoolProp import HAPropsSI, PropsSI


class ModelError(ValueError):
    """Entrada ausente, inválida ou fora do domínio conhecido."""


def number(data, key, minimum=None):
    value = data.get(key)
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not isfinite(value):
        raise ModelError(f"Informe um valor numérico finito para {key}.")
    if minimum is not None and value < minimum:
        raise ModelError(f"{key} deve ser maior ou igual a {minimum}.")
    return float(value)


@lru_cache(maxsize=512)
def saturation(fluid, dew_c):
    pressure = PropsSI("P", "T", dew_c + 273.15, "Q", 1, fluid)
    return (
        pressure,
        PropsSI("T", "P", pressure, "Q", 0, fluid) - 273.15,
        PropsSI("Hmass", "P", pressure, "Q", 0, fluid),
        PropsSI("Hmass", "P", pressure, "Q", 1, fluid),
    )


def refrigerant_temperature(fluid, dew_c, sat, enthalpy):
    pressure, bubble_c, liquid_h, vapor_h = sat
    if liquid_h <= enthalpy <= vapor_h:
        quality = (enthalpy - liquid_h) / (vapor_h - liquid_h)
        return bubble_c + quality * (dew_c - bubble_c)
    return PropsSI("T", "P", pressure, "Hmass", enthalpy, fluid) - 273.15


def air_state(temp_c, rh, pressure):
    if not 0 <= rh <= 1:
        raise ModelError("Umidade relativa deve estar entre 0 e 1.")
    args = ("T", temp_c + 273.15, "R", rh, "P", pressure)
    return (
        HAPropsSI("H", *args), HAPropsSI("W", *args),
        HAPropsSI("V", *args),
    )


def air_at(enthalpy, humidity, pressure):
    args = ("H", enthalpy, "W", humidity, "P", pressure)
    temp_k = HAPropsSI("T", *args)
    return temp_k - 273.15, HAPropsSI("R", "T", temp_k, "W", humidity, "P", pressure)


def fan_operating_point(coil):
    fan = coil.get("fan")
    if fan is None:
        flow = number(coil, "airflow_m3h", 1)
        rated_dp = coil.get("air_drop_pa")
        return flow, rated_dp, None

    count = number(fan, "count", 1)
    if not count.is_integer():
        raise ModelError("Quantidade de ventiladores deve ser inteira.")
    points = fan.get("curve", [])
    if len(points) < 2 or any(not isinstance(item, (list, tuple)) or len(item) != 2
                               or not all(isinstance(x, (int, float)) and isfinite(x) and x >= 0
                                          for x in item) for item in points):
        raise ModelError("Informe pelo menos dois pontos válidos de vazão e pressão do ventilador.")
    if any(b[0] <= a[0] or b[1] > a[1] for a, b in zip(points, points[1:])):
        raise ModelError("A curva deve ter vazão crescente e pressão não crescente.")
    rated_flow = number(coil, "airflow_m3h", 1)
    rated_dp = number(coil, "air_drop_pa", 0.01)
    external_dp = number(fan, "external_drop_at_rated_pa", 0)

    def dp_system(flow):
        return (rated_dp + external_dp) * (flow / rated_flow) ** 2

    for (q0, p0), (q1, p1) in zip(points, points[1:]):
        if p0 < dp_system(q0 * count) or p1 > dp_system(q1 * count):
            continue
        lo, hi = q0, q1
        for _ in range(35):
            middle = (lo + hi) / 2
            available = p0 + (p1 - p0) * (middle - q0) / (q1 - q0)
            if available > dp_system(middle * count):
                lo = middle
            else:
                hi = middle
        flow = (lo + hi) * count / 2
        watts = number(fan, "power_per_fan_w", 0) * count if "power_per_fan_w" in fan else None
        return flow, rated_dp * (flow / rated_flow) ** 2, watts
    raise ModelError("A curva cadastrada do ventilador não cruza a resistência do sistema.")


def compressor_values(compressor, te, tc):
    low_e, high_e, low_c, high_c = compressor["range_c"]
    if not low_e <= te <= high_e or not low_c <= tc <= high_c:
        raise ModelError("Ponto fora da faixa declarada da curva do compressor.")
    te2, tc2 = te * te, tc * tc
    terms = (1, te, tc, te2, te * tc, tc2, te2 * te, te2 * tc, te * tc2, tc2 * tc)
    values = {}
    for key in ("mass_flow_kg_s", "power_w", "current_a"):
        coeff = compressor.get(key)
        if coeff is None and key == "current_a":
            continue
        if not isinstance(coeff, list) or len(coeff) != 10 or not all(
            isinstance(x, (int, float)) and isfinite(x) for x in coeff
        ):
            raise ModelError(f"{key} deve ter dez coeficientes.")
        value = sum(c * t for c, t in zip(coeff, terms))
        if not isfinite(value) or value <= 0:
            raise ModelError(f"A curva do compressor retornou {key} inválido.")
        values[key] = value
    return values


def coil_conductance(coil):
    """UA em W/K a partir de resistências em série e eficiência aproximada da aleta."""
    if "ua_w_k" in coil:
        return number(coil, "ua_w_k", 0.01)
    geometry = coil["geometry"]
    tubes = number(geometry, "active_tubes", 1)
    if not tubes.is_integer():
        raise ModelError("Quantidade de tubos ativos deve ser inteira.")
    length = number(geometry, "tube_length_m", 0.001)
    outer = number(geometry, "tube_outer_m", 0.0001)
    inner = number(geometry, "tube_inner_m", 0.0001)
    thickness = number(geometry, "fin_thickness_m", 0.00001)
    pitch = number(geometry, "fin_pitch_m", 0.00001)
    half_span = number(geometry, "fin_half_span_m", 0.0001)
    fin_area = number(geometry, "net_fin_area_m2", 0)
    fin_k = number(geometry, "fin_conductivity_w_mk", 0.001)
    tube_k = number(geometry, "tube_conductivity_w_mk", 0.001)
    h_air = number(geometry, "air_film_w_m2k", 0.001)
    h_refrigerant = number(geometry, "refrigerant_film_w_m2k", 0.001)
    if inner >= outer or thickness >= pitch:
        raise ModelError("Diâmetros do tubo ou espessura e passo da aleta incompatíveis.")
    m_l = sqrt(2 * h_air / (fin_k * thickness)) * half_span
    eta = tanh(m_l) / m_l
    tube_area_exposed = pi * outer * length * tubes * (1 - thickness / pitch)
    internal_area = pi * inner * length * tubes
    resistance = (
        1 / (h_air * (tube_area_exposed + eta * fin_area))
        + log(outer / inner) / (2 * pi * tube_k * length * tubes)
        + 1 / (h_refrigerant * internal_area)
    )
    return 1 / resistance


def required_ua(air, fan, fluid, dew_c, sat, h_in, h_out, mass, temp_in, pressure, segments):
    """Integra dQ/ΔT com refrigerante e ar em contracorrente equivalente."""
    flow, dp, fan_w = fan
    air_h, air_w, specific_volume = air
    dry_mass = flow / (3600 * specific_volume)
    refrigerant_heat = (h_out - h_in) * mass
    cooling = refrigerant_heat > 0
    air_h_out = air_h - refrigerant_heat / dry_mass
    if cooling:
        # Aproximação de superfície úmida com ADP na temperatura de evaporação.
        surface_w = HAPropsSI("W", "T", dew_c + 273.15, "R", 1.0, "P", pressure)
        surface_h = HAPropsSI("H", "T", dew_c + 273.15, "R", 1.0, "P", pressure)
        wet_fraction = min(1.0, max(0.0, (air_h - air_h_out) / max(air_h - surface_h, 1.0)))
        air_w_out = air_w - max(0.0, air_w - surface_w) * wet_fraction
    else:
        air_w_out = air_w
    outlet_c, outlet_rh = air_at(air_h_out, air_w_out, pressure)
    required = 0.0
    for i in range(segments):
        position = (i + 0.5) / segments
        air_c, _ = air_at(
            air_h_out + position * (air_h - air_h_out),
            air_w_out + position * (air_w - air_w_out), pressure,
        )
        ref_c = refrigerant_temperature(fluid, dew_c, sat, h_in + position * (h_out - h_in))
        driving_temperature = air_c - ref_c if cooling else ref_c - air_c
        if driving_temperature <= 0:
            raise ModelError("Cruzamento de temperaturas entre o ar e o refrigerante.")
        required += abs(refrigerant_heat) / (segments * driving_temperature)
    sensible_w = dry_mass * (1006 + 1860 * air_w_out) * abs(temp_in - outlet_c)
    return required, {
        "capacity_w": abs(refrigerant_heat),
        "sensible_w": min(abs(refrigerant_heat), sensible_w),
        "latent_w": max(0.0, abs(refrigerant_heat) - sensible_w),
        "air_out_c": outlet_c, "air_out_rh": outlet_rh, "airflow_m3h": flow,
        "air_drop_pa": dp, "fan_power_w": fan_w,
        "condensate_kg_h": (air_w - air_w_out) * dry_mass * 3600,
    }


def evaluate(config, chamber, ambient, te, tc, segments, air_sides, conductances):
    fluid = config["refrigerant"]
    sh = number(config, "superheat_k", 0.01)
    sc = number(config, "subcooling_k", 0.01)
    air_pa = number(config, "atmospheric_pressure_pa", 1)
    cold_sat, hot_sat = saturation(fluid, te), saturation(fluid, tc)
    low, high = cold_sat[0], hot_sat[0]
    comp = compressor_values(config["compressor"], te, tc)
    mass, power = comp["mass_flow_kg_s"], comp["power_w"]
    heat_fraction = number(config["compressor"], "power_to_refrigerant_fraction", 0)
    if heat_fraction > 1:
        raise ModelError("Fração da potência cedida ao refrigerante deve estar entre 0 e 1.")
    suction_c, liquid_c = te + sh, hot_sat[1] - sc
    h_suction = PropsSI("Hmass", "P", low, "T", suction_c + 273.15, fluid)
    h_liquid = PropsSI("Hmass", "P", high, "T", liquid_c + 273.15, fluid)
    h_discharge = h_suction + power * heat_fraction / mass
    if h_liquid >= h_suction or h_discharge <= hot_sat[3]:
        raise ModelError("O compressor ou a expansão não fecham um ciclo físico.")
    evap_air, evap_fan = air_sides[0]
    cond_air, cond_fan = air_sides[1]
    ua_e, er = required_ua(evap_air, evap_fan, fluid, te, cold_sat, h_liquid, h_suction,
                          mass, chamber, air_pa, segments)
    ua_c, cr = required_ua(cond_air, cond_fan, fluid, tc, hot_sat, h_discharge, h_liquid,
                          mass, ambient, air_pa, segments)
    res = tuple(log(required / available) for required, available in zip((ua_e, ua_c), conductances))
    fan_w = [er["fan_power_w"], cr["fan_power_w"]]
    total_w = power + sum(fan_w) if all(w is not None for w in fan_w) else None
    quality = (h_liquid - cold_sat[2]) / (cold_sat[3] - cold_sat[2])
    warnings = ["Modelo aproximado para superfície úmida e contracorrente equivalente."]
    if te < 0 and er["condensate_kg_h"] > 0:
        warnings.append("Condição propícia a geada. Capacidade calculada sem crescimento de gelo.")
    return res, {
        "te_c": te, "tc_c": tc,
        "evaporator": {**er, "ua_w_k": conductances[0]},
        "condenser": {**cr, "ua_w_k": conductances[1]},
        "compressor": comp,
        "cycle_refrigerant_heat_from_compressor_w": power * heat_fraction,
        "suction_saturation_pa": low, "discharge_saturation_pa": high,
        "suction_temp_c": suction_c,
        "discharge_temp_c": refrigerant_temperature(fluid, tc, hot_sat, h_discharge),
        "superheat_k": sh, "subcooling_k": sc,
        "expansion_inlet_quality": min(1.0, max(0.0, quality)),
        "compressor_cop": er["capacity_w"] / power,
        "equipment_power_w": total_w,
        "equipment_cop": er["capacity_w"] / total_w if total_w else None,
        "warnings": warnings,
    }


def simulate(config, chamber, ambient, segments=12):
    """Resolve duas temperaturas de saturação sem extrapolar a curva cadastrada."""
    chamber = number({"chamber": chamber}, "chamber")
    ambient = number({"ambient": ambient}, "ambient")
    if not isinstance(segments, int) or not 2 <= segments <= 200:
        raise ModelError("O número de segmentos deve ser inteiro entre 2 e 200.")
    e0, e1, c0, c1 = config["compressor"]["range_c"]
    if not all(isinstance(x, (int, float)) and isfinite(x) for x in (e0, e1, c0, c1)) or e0 >= e1 or c0 >= c1:
        raise ModelError("Faixa inválida da curva do compressor.")
    compressor_values(config["compressor"], (e0 + e1) / 2, (c0 + c1) / 2)
    number(config, "superheat_k", 0.01)
    number(config, "subcooling_k", 0.01)
    if number(config["compressor"], "power_to_refrigerant_fraction", 0) > 1:
        raise ModelError("Fração da potência cedida ao refrigerante deve estar entre 0 e 1.")
    pressure = number(config, "atmospheric_pressure_pa", 1)
    saturation(config["refrigerant"], (e0 + e1) / 2)
    limits = (e0, min(e1, chamber - 0.25), max(c0, ambient + 0.25), c1)
    if limits[0] >= limits[1] or limits[2] >= limits[3]:
        return {"status": "outside_domain", "reason": "A faixa do compressor não cobre a condição de ar."}
    air_sides, conductances = [], []
    for side, temperature in (("evaporator", chamber), ("condenser", ambient)):
        coil = config[side]
        conductances.append(coil_conductance(coil))
        air_sides.append((
            air_state(temperature, number(coil, "inlet_rh", 0), pressure),
            fan_operating_point(coil),
        ))

    def candidate(te, tc):
        if not limits[0] <= te <= limits[1] or not limits[2] <= tc <= limits[3] or te >= tc:
            return None
        try:
            residuals, result = evaluate(config, chamber, ambient, te, tc, segments, air_sides, conductances)
            return max(map(abs, residuals)), te, tc, result
        except (ValueError, OverflowError):
            return None

    width_e, width_c = limits[1] - limits[0], limits[3] - limits[2]
    best = None
    for e_share in (0.2, 0.5, 0.8):
        for c_share in (0.2, 0.5, 0.8):
            point = candidate(limits[0] + e_share * width_e, limits[2] + c_share * width_c)
            if point and (best is None or point[0] < best[0]):
                best = point
    if best is None:
        return {"status": "no_solution", "reason": "Nenhum estado físico na busca inicial; confira pressões, curva e UA."}
    step_e, step_c = width_e / 4, width_c / 4
    for iteration in range(1, 61):
        residual, te, tc, result = best
        if residual < 0.005:
            return {"status": "converged", "iterations": iteration, "ua_log_residual": residual, **result}
        neighbors = [candidate(te + de * step_e, tc + dc * step_c)
                     for de, dc in ((-1, 0), (1, 0), (0, -1), (0, 1), (-1, -1), (-1, 1), (1, -1), (1, 1))]
        next_best = min((p for p in neighbors if p is not None), key=lambda p: p[0], default=best)
        if next_best[0] < residual:
            best = next_best
        else:
            step_e /= 2
            step_c /= 2
            if max(step_e, step_c) < 0.001:
                break
    return {"status": "not_converged", "ua_log_residual": best[0],
            "reason": "Balanço dos dois aletados fora da tolerância."}


def simulate_grid(config, conditions, segments=12):
    """O tamanho do lote é definido pela lista de condições recebida."""
    results = []
    for condition in conditions:
        try:
            outcome = simulate(config, condition["chamber_c"], condition["ambient_c"], segments)
        except (KeyError, TypeError, ValueError) as error:
            outcome = {"status": "invalid_input", "reason": str(error)}
        results.append({**condition, **outcome})
    return results
