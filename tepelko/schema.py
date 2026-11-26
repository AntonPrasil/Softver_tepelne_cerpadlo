"""Definície parametrov objektov. Z nich sa generujú formuláre v GUI aj predvolené hodnoty.

Pole: (kľúč, popis, jednotka, typ, predvolená hodnota, nápoveda)
typ: float | int | str | choice:<a|b|c> | list12 | list24 | file | ref:<typy> | refs:<typy> | auto_float
"""
from __future__ import annotations

P = tuple  # (key, label, unit, type, default, help)

OBJECT_TYPES = {
    "boiler": {
        "label": "Kotolňa / zdroj CZT", "geom": "point", "color": "#c0392b", "icon": "K",
        "groups": {
            "Potreba tepla siete": [
                P(("annual_heat_MWh", "Ročná dodávka tepla do siete", "MWh/r", "float", 14000.0, "Teplo dodané do siete vrátane TV")),
                P(("dhw_share", "Podiel prípravy TV", "-", "float", 0.25, "")),
                P(("heating_limit_C", "Hranica vykurovania (denný priemer)", "°C", "float", 13.0, "")),
                P(("t_indoor", "Vnútorná výpočtová teplota", "°C", "float", 20.0, "")),
            ],
            "Teploty v sieti (ekvitermická krivka)": [
                P(("t_design_C", "Výpočtová vonkajšia teplota", "°C", "float", -13.0, "")),
                P(("t_switch_C", "Koniec ekvitermickej krivky", "°C", "float", 15.0, "")),
                P(("t_supply_design", "Prívod pri výpočtovej teplote", "°C", "float", 85.0, "")),
                P(("t_return_design", "Spiatočka pri výpočtovej teplote", "°C", "float", 55.0, "")),
                P(("t_supply_min", "Prívod v lete (TV)", "°C", "float", 65.0, "")),
                P(("t_return_min", "Spiatočka v lete", "°C", "float", 40.0, "")),
            ],
            "Teplo v kotolni (odpadové teplo)": [
                P(("room_heat_kw", "Teplo uvoľnené v kotolni (plášť kotlov, rozvody)", "kW", "float", 60.0,
                   "Pri plnom výkone; počas roka sa mení úmerne výrobe tepla")),
                P(("room_temp_C", "Teplota vzduchu v kotolni", "°C", "float", 28.0, "")),
                P(("room_envelope_UA", "Straty obálkou kotolne (UA)", "W/K", "float", 400.0, "Prechod tepla + tepelné mosty")),
                P(("room_infiltration_m3h", "Infiltrácia / vetranie netesnosťami", "m³/h", "float", 800.0, "")),
            ],
        },
    },
    "wwtp": {
        "label": "Čistiareň odpadových vôd (ČOV)", "geom": "point", "color": "#2471a3", "icon": "Č",
        "groups": {
            "Prietok": [
                P(("flow_m3_day", "Priemerný denný prietok", "m³/deň", "float", 1800.0, "")),
                P(("monthly_factors", "Mesačné koeficienty prietoku (I–XII)", "-", "list12",
                   [1.05, 1.05, 1.15, 1.1, 1.0, 0.95, 0.9, 0.9, 0.95, 0.95, 1.0, 1.0], "Prívalové vody, sezónnosť")),
                P(("diurnal_profile", "Denný profil prietoku (0–23 h)", "-", "list24",
                   [0.55, 0.5, 0.45, 0.45, 0.5, 0.65, 0.9, 1.2, 1.35, 1.35, 1.3, 1.25, 1.2, 1.15, 1.1, 1.05,
                    1.05, 1.1, 1.2, 1.3, 1.25, 1.1, 0.9, 0.7], "Normuje sa na priemer 1")),
                P(("flow_csv", "Namerané prietoky (CSV: time, m3h)", "", "file", "", "Ak je zadané, nahrádza profil")),
            ],
            "Teplota odpadovej vody": [
                P(("a", "Model T = a + b·T_vzduch: a", "°C", "float", 11.0, "")),
                P(("b", "Model T = a + b·T_vzduch: b", "-", "float", 0.42, "")),
                P(("lag_days", "Zotrvačnosť (kĺzavý priemer)", "dni", "int", 21, "")),
                P(("t_min", "Minimálna teplota", "°C", "float", 8.5, "")),
                P(("t_max", "Maximálna teplota", "°C", "float", 21.0, "")),
                P(("temperature_csv", "Namerané teploty (CSV: time, t)", "", "file", "", "")),
            ],
            "Odber tepla z odtoku (vyčistená voda)": [
                P(("dt_max", "Max. ochladenie", "K", "float", 5.0, "")),
                P(("t_out_min", "Min. teplota vypúšťanej vody", "°C", "float", 4.0, "")),
                P(("effluent_offset_K", "Rozdiel odtok – prítok", "K", "float", -0.3, "")),
            ],
            "Obmedzenia pre surovú vodu v stoke": [
                P(("t_wwtp_inflow_min", "Min. teplota prítoku do ČOV (nitrifikácia)", "°C", "float", 10.0, "")),
                P(("max_wwtp_drop_K", "Max. pokles teploty na prítoku", "K", "float", 1.0, "")),
            ],
        },
    },
    "sewer": {
        "label": "Kanalizačný zberač (surová OV)", "geom": "point", "color": "#7d6608", "icon": "S",
        "groups": {"Zberač": [
            P(("wwtp", "Patrí k ČOV", "", "ref:wwtp", "", "")),
            P(("flow_share", "Podiel prietoku ČOV v zberači", "-", "float", 0.6, "")),
            P(("sewer_offset_K", "Teplota oproti prítoku ČOV", "K", "float", 0.5, "V stoke je voda trochu teplejšia")),
            P(("dt_max", "Max. ochladenie", "K", "float", 4.0, "")),
        ]},
    },
    "river": {
        "label": "Rieka / vodný tok", "geom": "point", "color": "#1abc9c", "icon": "R",
        "groups": {"Rieka": [
            P(("usable_flow_m3_s", "Využiteľný prietok", "m³/s", "float", 0.15, "Podľa povolenia (napr. časť Q355)")),
            P(("a", "Model T = a + b·T_vzduch: a", "°C", "float", 4.0, "")),
            P(("b", "Model T = a + b·T_vzduch: b", "-", "float", 0.75, "")),
            P(("lag_days", "Zotrvačnosť", "dni", "int", 10, "")),
            P(("t_min", "Min. teplota", "°C", "float", 0.5, "")),
            P(("t_max", "Max. teplota", "°C", "float", 24.0, "")),
            P(("dt_max", "Max. ochladenie", "K", "float", 3.0, "")),
            P(("t_out_min", "Min. teplota po ochladení", "°C", "float", 0.5, "")),
        ]},
    },
    "source": {
        "label": "Iný zdroj tepla", "geom": "point", "color": "#8e44ad", "icon": "Z",
        "groups": {"Zdroj": [
            P(("t_in", "Teplota média", "°C", "float", 25.0, "Napr. priemyselné odpadové teplo, vrt")),
            P(("flow_kg_s", "Prietok média", "kg/s", "float", 10.0, "")),
            P(("dt_max", "Max. ochladenie", "K", "float", 8.0, "")),
        ]},
    },
    "hp_site": {
        "label": "Miesto tepelného čerpadla", "geom": "point", "color": "#d35400", "icon": "TČ",
        "groups": {"Miesto": [P(("note", "Poznámka", "", "str", "", ""))]},
    },
    "pipe": {
        "label": "Potrubie", "geom": "line", "color": "#e67e22", "icon": "",
        "groups": {"Potrubie": [
            P(("kind", "Druh", "", "choice:hot|cold", "hot",
               "hot = teplovod TČ → sieť (predizolované); cold = privedenie zdroja k TČ")),
            P(("length_override_m", "Dĺžka (0 = z mapy)", "m", "float", 0.0, "")),
            P(("u_w_mk", "Lineárny súčiniteľ prechodu tepla (1 rúra)", "W/mK", "float", 0.30, "hot ~0,25–0,35; cold ~1–2")),
            P(("r_pa_m", "Merná tlaková strata", "Pa/m", "float", 120.0, "")),
            P(("eta_pump", "Účinnosť čerpadla", "-", "float", 0.65, "")),
            P(("cost_eur_m", "Cena", "€/m", "float", 650.0, "")),
        ]},
    },
}

SOURCE_AIR = "__air__"
SOURCE_BOILER_ROOM = "__boiler_room__"

VARIANT_SCHEMA = {
    "Zapojenie": [
        P(("boiler", "Sieť / kotolňa", "", "ref:boiler", "", "")),
        P(("source", "Nízkopotenciálny zdroj", "", "ref:wwtp|sewer|river|source|__air__|__boiler_room__", "", "")),
        P(("hp_site", "Umiestnenie TČ", "", "ref:hp_site|boiler|wwtp|river|source|sewer", "", "Len informatívne – vplyv cez potrubia")),
        P(("pipes", "Použité potrubia", "", "refs:pipe", [], "Dĺžky a druh sa berú z objektov potrubí")),
    ],
    "Tepelné čerpadlo": [
        P(("capacity_kw", "Tepelný výkon (0 = automaticky)", "kW", "float", 0.0, "")),
        P(("max_share_of_peak", "Max. podiel zo špičky (auto)", "-", "float", 0.35, "")),
        P(("method", "Model COP", "", "choice:lorenz|coolprop", "lorenz", "")),
        P(("eta_lorenz", "Lorenzova účinnosť", "-", "float", 0.52, "")),
        P(("refrigerant", "Chladivo (CoolProp)", "", "choice:R717|R1234ze(Z)|R600a|R290|R134a|R744", "R717", "")),
        P(("eta_isentropic", "Izoentropická účinnosť kompresora", "-", "float", 0.72, "")),
        P(("approach_evap_K", "Teplotný rozdiel výparník", "K", "float", 3.0, "")),
        P(("approach_cond_K", "Teplotný rozdiel kondenzátor", "K", "float", 3.0, "")),
        P(("t_out_max", "Max. výstupná teplota TČ", "°C", "float", 85.0, "")),
        P(("min_load", "Min. čiastočné zaťaženie", "-", "float", 0.15, "")),
        P(("aux_share_of_evap", "Pomocná energia (podiel z výparníka)", "-", "float", 0.015, "")),
        P(("capex_extra_eur", "Ďalšie investície (odber, filtre…)", "€", "float", 150000.0, "")),
        P(("hp_capex_eur_kw", "Merná cena TČ", "€/kW", "float", 900.0, "")),
    ],
}

PROJECT_SCHEMA = {
    "Lokalita": [
        P(("name", "Názov lokality", "", "str", "Nová lokalita", "")),
        P(("lat", "Zemepisná šírka", "°", "float", 48.72, "")),
        P(("lon", "Zemepisná dĺžka", "°", "float", 21.26, "")),
    ],
    "Klíma": [
        P(("climate_source", "Zdroj klímy", "", "choice:open-meteo|pvgis|epw|synthetic", "open-meteo", "")),
        P(("climate_year", "Rok (Open-Meteo)", "", "int", 2023, "")),
        P(("epw_path", "EPW súbor", "", "file", "", "")),
    ],
    "Zemina": [
        P(("soil_t_mean", "Priemerná teplota zeminy", "°C", "float", 9.5, "")),
        P(("soil_amp", "Amplitúda teploty zeminy", "K", "float", 6.0, "")),
    ],
    "Ekonomika": [
        P(("gas_price_eur_mwh", "Cena plynu", "€/MWh", "float", 55.0, "")),
        P(("el_price_eur_mwh", "Cena elektriny", "€/MWh", "float", 140.0, "")),
        P(("boiler_eff", "Účinnosť kotla", "-", "float", 0.92, "")),
        P(("co2_gas_t_mwh", "Emisie plyn", "t/MWh", "float", 0.202, "")),
        P(("co2_el_t_mwh", "Emisie elektrina", "t/MWh", "float", 0.12, "")),
        P(("hp_om_eur_mwh", "Údržba TČ", "€/MWh", "float", 3.0, "")),
    ],
}


def fields(groups: dict):
    for g, items in groups.items():
        for it in items:
            yield g, it


def defaults(groups: dict) -> dict:
    import copy
    return {it[0]: copy.deepcopy(it[4]) for _, it in fields(groups)}
