# Tepelko – simulácia umiestnenia tepelných čerpadiel

Desktopový program pre Windows na porovnanie, **kde umiestniť veľké tepelné čerpadlo** v sústave CZT:
pri čistiarni odpadových vôd, v kotolni, pri rieke alebo inde. Hodinová simulácia celého roka (8760 h)
porovnáva varianty podľa COP/SCOP, SPF celého systému (vrátane čerpadiel a strát potrubí), množstva
nízkopotenciálneho tepla, pokrytia potreby, úspor, CO2 a návratnosti.

## Inštalácia
Stiahni `Tepelko-Setup-*.exe` zo záložky **Actions** (posledné úspešné zostavenie → Artifacts)
alebo z **Releases** a spusti ho. Projekty sa ukladajú ako súbory `*.tcp`.

## Ako sa s programom pracuje
1. **Lokalita** – do poľa „Hľadať obec“ napíš názov obce (mapa OpenStreetMap, vyžaduje internet).
2. **Geometria** – na paneli nástrojov vyber typ objektu (K kotolňa, Č ČOV, S zberač, R rieka, Z iný zdroj,
   TČ miesto TČ, potrubie) a klikni do mapy. Potrubie kreslíš bodmi trasy, dĺžka sa vypočíta sama.
   *Lokalita → Nájsť objekty v okolí* navrhne ČOV/kotolne/rieky z OSM.
3. **Parametre** – vyber objekt v strome alebo na mape a vyplň ho v paneli *Vlastnosti*
   (prietoky ČOV vrátane mesačného a denného profilu alebo nameraných CSV, teploty siete, teplo v kotolni…).
4. **Varianty** – každý variant = sieť (kotolňa) + nízkopotenciálny zdroj + miesto TČ + použité potrubia + parametre TČ.
5. **Výpočet (F5)** – klimatické dáta (teplota, vietor, žiarenie) sa stiahnu z Open-Meteo/PVGIS alebo načítajú z EPW.
   Výsledky: súhrnná tabuľka, porovnanie, mesačné COP, krivky trvania, hodinové priebehy, bilancia kotolne, export do Excelu.

## Výpočtové modely (1. etapa)
- **COP**: Lorenzov model s účinnosťou η (rýchly) alebo CoolProp parný obeh so skutočným chladivom.
- **Odpadová voda**: T = a + b·T_vzduch (kĺzavý priemer) alebo namerané hodnoty; odtok z ČOV obmedzený min. teplotou
  vypúšťania, surová OV v stoke obmedzená min. teplotou na prítoku ČOV (nitrifikácia).
- **Potrubia**: teplovod (straty do zeme, čerpanie, pokles teploty), studené potrubie (výmena so zeminou, čerpanie).
- **Kotolňa**: uvoľnené teplo vs. straty obálkou a infiltráciou → využiteľné odpadové teplo pre TČ.

## Plán ďalších etáp
- 2. etapa: budovy – konštrukcie (vrstvy, U), tepelné mosty, infiltrácia, vnútorné zisky; hodinový model podľa ISO 52016.
- 3. etapa: vietor a jeho smer, tienenie okolitou zástavbou, slnečné žiarenie (zisky budov, vplyv na COP vzduchových TČ).
- 4. etapa: správa variantov, citlivostné analýzy, protokol do PDF.

## Vývoj
```bash
pip install -r requirements.txt
python tepelko_app.py          # spustenie
python -m pytest tests         # testy výpočtového jadra
```
Inštalátor zostavuje GitHub Actions (`.github/workflows/build-windows.yml`): PyInstaller + Inno Setup.
Tag `v0.2.0` vytvorí Release s inštalátorom.

Výsledky sú orientačné a treba ich overiť projektantom. Mapové podklady © prispievatelia OpenStreetMap.
