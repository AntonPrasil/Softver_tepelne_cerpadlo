"""Definície parametrov objektov. Z nich sa generujú formuláre (karty) v GUI aj predvolené hodnoty.

Pole: (kľúč, popis, jednotka, typ, predvolená hodnota, nápoveda)
typ: float | int | str | choice:<a|b|c> | list4 | list8 | list12 | list24 | file |
     ref:<typy> | refs:<typy> | con:<wall|roof|floor|window>
"""
from __future__ import annotations
import copy


def F(key, label, unit, typ, default, help=""):
    return (key, label, unit, typ, default, help)


# geom: polygon (pôdorys s výškou) | point | line;  size: predvolený obdĺžnik [m] pri vložení bodom
OBJECT_TYPES = {
    "building": {
        "label": "Budova (odberateľ tepla)", "short": "Budova", "geom": "polygon", "color": "#5c7cfa", "icon": "B",
        "size": (40.0, 12.0),
        "groups": {
            "Všeobecné": [
                F("use", "Využitie", "", "choice:bytový dom|rodinný dom|administratíva|škola|nemocnica|obchod|iné",
                  "bytový dom"),
                F("boiler", "Napojená na sieť (kotolňu)", "", "ref:boiler", "", "Teplo budovy sa pripočíta k potrebe siete"),
                F("height_m", "Výška budovy", "m", "float", 24.0, "Zmena sa hneď prejaví v 3D"),
                F("floors", "Počet vykurovaných podlaží", "", "int", 8),
                F("net_area_factor", "Podiel podlahovej plochy z hrubej", "-", "float", 0.85),
                F("thermal_mass", "Tepelná kapacita", "", "choice:ľahká|stredná|ťažká|veľmi ťažká", "ťažká",
                  "ISO 13790: panelové domy = ťažká"),
            ],
            "Konštrukcie": [
                F("con_wall", "Obvodová stena", "", "con:wall", "stena_panel_eps100"),
                F("con_roof", "Strecha", "", "con:roof", "strecha_plocha_mw200"),
                F("con_floor", "Podlaha (nad suterénom/zeminou)", "", "con:floor", "podlaha_suteren"),
                F("floor_b", "Teplotný redukčný faktor podlahy b", "-", "float", 0.5, "Nevykurovaný suterén ≈ 0,5; zemina ≈ 0,6"),
                F("con_window", "Okná", "", "con:window", "okno_dvojsklo"),
                F("wwr", "Podiel okien na fasáde S / V / J / Z", "-", "list4", [0.25, 0.25, 0.25, 0.25],
                  "Fasády sa určia z pôdorysu podľa orientácie"),
                F("frame_fraction", "Podiel rámu okna", "-", "float", 0.25),
                F("shading_fc", "Faktor pohyblivého tienenia okien", "-", "float", 1.0, "1 = bez tienenia, 0,6 = žalúzie"),
                F("thermal_bridges_dU", "Prirážka na tepelné mosty ΔU", "W/m²K", "float", 0.10, "0,05 dobre riešené; 0,10 bežné; 0,15 zlé"),
            ],
            "Vetranie a vietor": [
                F("n50", "Prievzdušnosť n50 (blower door test)", "1/h", "float", 4.0, "Staré budovy 5–8, obnovené 2–4, nové < 1,5"),
                F("shielding", "Chránenosť pred vetrom", "", "choice:nechránená|stredne chránená|veľmi chránená", "stredne chránená",
                  "EN 12831 / ISO 13789"),
                F("terrain", "Terén", "", "choice:otvorený|predmestie|mesto", "predmestie"),
                F("vent_ach", "Mechanické / hygienické vetranie", "1/h", "float", 0.3),
                F("hr_eff", "Účinnosť rekuperácie", "-", "float", 0.0),
            ],
            "Vnútorné zisky": [
                F("gains_wm2", "Vnútorné zisky (ľudia, spotrebiče, svetlo)", "W/m²", "float", 4.0, "Bývanie 3–5, kancelárie 8–12"),
                F("gains_extra_w", "Ďalšie zisky (napr. technológia)", "W", "float", 0.0),
                F("gains_profile", "Časový profil ziskov", "", "choice:bývanie|kancelária|škola|nepretržite", "bývanie"),
            ],
            "Vykurovanie a TV": [
                F("t_set", "Vnútorná teplota – deň", "°C", "float", 20.0),
                F("t_setback", "Vnútorná teplota – útlm (22–6 h)", "°C", "float", 20.0),
                F("heating_limit_C", "Vykurovacie obdobie: denný priemer pod", "°C", "float", 13.0),
                F("p_max_wm2", "Max. výkon vykurovania", "W/m²", "float", 120.0),
                F("dhw_kwh_m2a", "Príprava teplej vody", "kWh/m²·r", "float", 25.0),
            ],
            "Okolie (tienenie, vietor)": [
                F("horizon_deg", "Výška horizontu S/SV/V/JV/J/JZ/Z/SZ", "°", "list8", [0.0] * 8,
                  "Tienenie slnka okolitou zástavbou – vyplní sa analýzou okolia z mapy"),
                F("wind_shelter", "Tienenie vetra S/SV/V/JV/J/JZ/Z/SZ (0–1)", "-", "list8", [0.0] * 8,
                  "0 = voľne, 1 = úplne zakryté – vyplní sa analýzou okolia z mapy"),
            ],
        },
    },
    "boiler": {
        "label": "Kotolňa / zdroj CZT", "short": "Kotolňa", "geom": "polygon", "color": "#c0392b", "icon": "K",
        "size": (24.0, 16.0),
        "groups": {
            "Potreba tepla siete": [
                F("height_m", "Výška objektu", "m", "float", 8.0),
                F("demand_mode", "Potreba tepla siete", "", "choice:z napojených budov|zadaná ročná hodnota",
                  "z napojených budov", "Ak nie je napojená žiadna budova, použije sa ročná hodnota"),
                F("network_loss_share", "Straty v rozvodoch siete", "-", "float", 0.10),
                F("annual_heat_MWh", "Ročná dodávka tepla (ak nie z budov)", "MWh/r", "float", 14000.0),
                F("dhw_share", "Podiel TV (ak nie z budov)", "-", "float", 0.25),
                F("heating_limit_C", "Hranica vykurovania (ak nie z budov)", "°C", "float", 13.0),
                F("t_indoor", "Vnútorná teplota (ak nie z budov)", "°C", "float", 20.0),
            ],
            "Teploty v sieti": [
                F("t_design_C", "Výpočtová vonkajšia teplota", "°C", "float", -13.0),
                F("t_switch_C", "Koniec ekvitermickej krivky", "°C", "float", 15.0),
                F("t_supply_design", "Prívod pri výpočtovej teplote", "°C", "float", 85.0),
                F("t_return_design", "Spiatočka pri výpočtovej teplote", "°C", "float", 55.0),
                F("t_supply_min", "Prívod v lete (TV)", "°C", "float", 65.0),
                F("t_return_min", "Spiatočka v lete", "°C", "float", 40.0),
            ],
            "Teplo v kotolni": [
                F("room_heat_kw", "Teplo uvoľnené v kotolni (plášte, rozvody)", "kW", "float", 60.0,
                  "Pri plnom výkone; mení sa úmerne výrobe"),
                F("room_temp_C", "Teplota vzduchu v kotolni", "°C", "float", 28.0),
                F("room_envelope_UA", "Straty obálkou kotolne (prechod + mosty)", "W/K", "float", 400.0),
                F("room_infiltration_m3h", "Infiltrácia / vetranie netesnosťami", "m³/h", "float", 800.0),
            ],
        },
    },
    "wwtp": {
        "label": "Čistiareň odpadových vôd (ČOV)", "short": "ČOV", "geom": "polygon", "color": "#2471a3", "icon": "Č",
        "size": (80.0, 50.0),
        "groups": {
            "Prietok": [
                F("height_m", "Výška objektov", "m", "float", 4.0),
                F("flow_m3_day", "Priemerný denný prietok", "m³/deň", "float", 1800.0),
                F("monthly_factors", "Mesačné koeficienty prietoku", "-", "list12",
                  [1.05, 1.05, 1.15, 1.1, 1.0, 0.95, 0.9, 0.9, 0.95, 0.95, 1.0, 1.0], "Prívalové vody, sezónnosť"),
                F("diurnal_profile", "Denný profil prietoku (0–23 h)", "-", "list24",
                  [0.55, 0.5, 0.45, 0.45, 0.5, 0.65, 0.9, 1.2, 1.35, 1.35, 1.3, 1.25, 1.2, 1.15, 1.1, 1.05,
                   1.05, 1.1, 1.2, 1.3, 1.25, 1.1, 0.9, 0.7], "Normuje sa na priemer 1"),
                F("flow_csv", "Namerané prietoky (CSV: čas; m3/h)", "", "file", "", "Ak je zadané, nahrádza profil"),
            ],
            "Teplota odpadovej vody": [
                F("a", "Model T = a + b·T_vzduch: a", "°C", "float", 11.0),
                F("b", "Model T = a + b·T_vzduch: b", "-", "float", 0.42),
                F("lag_days", "Zotrvačnosť (kĺzavý priemer)", "dni", "int", 21),
                F("t_min", "Minimálna teplota", "°C", "float", 8.5),
                F("t_max", "Maximálna teplota", "°C", "float", 21.0),
                F("temperature_csv", "Namerané teploty (CSV: čas; °C)", "", "file", ""),
            ],
            "Odber z odtoku": [
                F("dt_max", "Max. ochladenie vyčistenej vody", "K", "float", 5.0),
                F("t_out_min", "Min. teplota vypúšťanej vody", "°C", "float", 4.0),
                F("effluent_offset_K", "Rozdiel odtok – prítok", "K", "float", -0.3),
            ],
            "Obmedzenia pre stoku": [
                F("t_wwtp_inflow_min", "Min. teplota prítoku do ČOV (nitrifikácia)", "°C", "float", 10.0),
                F("max_wwtp_drop_K", "Max. pokles teploty na prítoku", "K", "float", 1.0),
            ],
        },
    },
    "hp_site": {
        "label": "Strojovňa tepelného čerpadla", "short": "Miesto TČ", "geom": "polygon", "color": "#e8590c", "icon": "TČ",
        "size": (12.0, 8.0),
        "groups": {"Miesto": [F("height_m", "Výška objektu", "m", "float", 4.0), F("note", "Poznámka", "", "str", "")]},
    },
    "sewer": {
        "label": "Kanalizačný zberač (surová OV)", "short": "Zberač", "geom": "point", "color": "#7d6608", "icon": "S",
        "groups": {"Zberač": [
            F("wwtp", "Patrí k ČOV", "", "ref:wwtp", ""),
            F("flow_share", "Podiel prietoku ČOV v zberači", "-", "float", 0.6),
            F("sewer_offset_K", "Teplota oproti prítoku ČOV", "K", "float", 0.5),
            F("dt_max", "Max. ochladenie", "K", "float", 4.0),
        ]},
    },
    "river": {
        "label": "Rieka / vodný tok (odber)", "short": "Rieka", "geom": "point", "color": "#0ca678", "icon": "R",
        "groups": {"Rieka": [
            F("usable_flow_m3_s", "Využiteľný prietok", "m³/s", "float", 0.15, "Podľa povolenia (napr. časť Q355)"),
            F("a", "Model T = a + b·T_vzduch: a", "°C", "float", 4.0),
            F("b", "Model T = a + b·T_vzduch: b", "-", "float", 0.75),
            F("lag_days", "Zotrvačnosť", "dni", "int", 10),
            F("t_min", "Min. teplota", "°C", "float", 0.5),
            F("t_max", "Max. teplota", "°C", "float", 24.0),
            F("dt_max", "Max. ochladenie", "K", "float", 3.0),
            F("t_out_min", "Min. teplota po ochladení", "°C", "float", 0.5),
        ]},
    },
    "source": {
        "label": "Iný zdroj tepla", "short": "Iný zdroj", "geom": "point", "color": "#8e44ad", "icon": "Z",
        "groups": {"Zdroj": [
            F("t_in", "Teplota média", "°C", "float", 25.0, "Napr. priemyselné odpadové teplo, vrt"),
            F("flow_kg_s", "Prietok média", "kg/s", "float", 10.0),
            F("dt_max", "Max. ochladenie", "K", "float", 8.0),
        ]},
    },
    "pipe": {
        "label": "Potrubie", "short": "Potrubie", "geom": "line", "color": "#e67e22", "icon": "",
        "groups": {"Potrubie": [
            F("kind", "Druh", "", "choice:hot|cold", "hot", "hot = teplovod TČ → sieť; cold = privedenie zdroja k TČ"),
            F("length_override_m", "Dĺžka (0 = podľa trasy v mape)", "m", "float", 0.0),
            F("u_w_mk", "Lineárny súčiniteľ prechodu tepla (1 rúra)", "W/mK", "float", 0.30, "teplovod 0,25–0,35; studené 1–2"),
            F("r_pa_m", "Merná tlaková strata", "Pa/m", "float", 120.0),
            F("eta_pump", "Účinnosť čerpadla", "-", "float", 0.65),
            F("cost_eur_m", "Cena", "€/m", "float", 650.0),
        ]},
    },
}

SOURCE_AIR = "__air__"
SOURCE_BOILER_ROOM = "__boiler_room__"

VARIANT_SCHEMA = {
    "Zapojenie": [
        F("boiler", "Sieť / kotolňa", "", "ref:boiler", ""),
        F("source", "Nízkopotenciálny zdroj", "", "ref:wwtp|sewer|river|source|__air__|__boiler_room__", ""),
        F("hp_site", "Umiestnenie TČ", "", "ref:hp_site|boiler|wwtp|river|source|sewer", "", "Informatívne – vplyv cez potrubia"),
        F("pipes", "Použité potrubia", "", "refs:pipe", [], "Dĺžky a druh sa berú z potrubí v mape"),
    ],
    "Tepelné čerpadlo": [
        F("capacity_kw", "Tepelný výkon (0 = automaticky)", "kW", "float", 0.0),
        F("max_share_of_peak", "Max. podiel zo špičky (auto)", "-", "float", 0.35),
        F("method", "Model COP", "", "choice:lorenz|coolprop", "lorenz"),
        F("eta_lorenz", "Lorenzova účinnosť", "-", "float", 0.52),
        F("refrigerant", "Chladivo (CoolProp)", "", "choice:R717|R1234ze(Z)|R600a|R290|R134a", "R717"),
        F("eta_isentropic", "Izoentropická účinnosť kompresora", "-", "float", 0.72),
        F("approach_evap_K", "Teplotný rozdiel výparník", "K", "float", 3.0),
        F("approach_cond_K", "Teplotný rozdiel kondenzátor", "K", "float", 3.0),
        F("t_out_max", "Max. výstupná teplota TČ", "°C", "float", 85.0),
        F("min_load", "Min. čiastočné zaťaženie", "-", "float", 0.15),
        F("aux_share_of_evap", "Pomocná energia (podiel z výparníka)", "-", "float", 0.015),
        F("air_solar_K", "Vzduch: ohrev pri výparníku slnkom", "K/(kW/m²)", "float", 0.0,
          "Len pre vzduchový zdroj; výparník na slnku ≈ 2–4 K pri 1000 W/m²"),
    ],
    "Ekonomika": [
        F("capex_extra_eur", "Ďalšie investície (odber, filtre…)", "€", "float", 150000.0),
        F("hp_capex_eur_kw", "Merná cena TČ", "€/kW", "float", 900.0),
    ],
}

PROJECT_SCHEMA = {
    "Lokalita": [
        F("name", "Názov projektu / lokality", "", "str", "Nová lokalita"),
        F("lat", "Zemepisná šírka", "°", "float", 48.72),
        F("lon", "Zemepisná dĺžka", "°", "float", 21.26),
    ],
    "Klíma": [
        F("climate_source", "Zdroj klímy", "", "choice:open-meteo|pvgis|epw|synthetic", "open-meteo",
          "open-meteo = skutočný rok (ERA5); pvgis = typický rok; epw = vlastný súbor"),
        F("climate_year", "Rok (Open-Meteo)", "", "int", 2023),
        F("epw_path", "EPW súbor", "", "file", ""),
    ],
    "Zemina": [
        F("soil_t_mean", "Priemerná teplota zeminy", "°C", "float", 9.5),
        F("soil_amp", "Amplitúda teploty zeminy", "K", "float", 6.0),
    ],
    "Ekonomika": [
        F("gas_price_eur_mwh", "Cena plynu", "€/MWh", "float", 55.0),
        F("el_price_eur_mwh", "Cena elektriny", "€/MWh", "float", 140.0),
        F("boiler_eff", "Účinnosť kotla", "-", "float", 0.92),
        F("co2_gas_t_mwh", "Emisie plyn", "t/MWh", "float", 0.202),
        F("co2_el_t_mwh", "Emisie elektrina", "t/MWh", "float", 0.12),
        F("hp_om_eur_mwh", "Údržba TČ", "€/MWh", "float", 3.0),
    ],
}

DIR4 = ["S", "V", "J", "Z"]
DIR8 = ["S", "SV", "V", "JV", "J", "JZ", "Z", "SZ"]


def fields(groups: dict):
    for g, items in groups.items():
        for it in items:
            yield g, it


def defaults(groups: dict) -> dict:
    return {it[0]: copy.deepcopy(it[4]) for _, it in fields(groups)}
