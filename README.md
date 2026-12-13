# Päivän lounas – paivanlounas.fi

Helsingin lounaslistat kartalla. Listat haetaan joka arkiaamu automaattisesti ketjujen rajapinnoista (Compass, Sodexo, UniCafe), Raflaamon julkiselta lounassivulta ja ravintoloiden omilta sivuilta.

## Päivittäinen ajo
`.github/workflows/daily.yml` ajaa ma–pe klo 04:07 ja 08:37 UTC:
`pipeline/daily.py` → `build/build_site.py` → `wrangler pages deploy` (Cloudflare Pages -projekti `paivanlounas`).

Tarvitaan:
- Salaisuus `CLOUDFLARE_API_TOKEN` (Cloudflare Pages: Edit)
- Muuttuja `CLOUDFLARE_ACCOUNT_ID`
- Muuttuja `PUBLIC=1`, kun esikatselutila (noindex) poistetaan.

Käsin ajo: Actions → Daily update → Run workflow.

## Paikallisesti
```
npm install --no-save leaflet@1.9.4
python3 -I pipeline/daily.py 2026-11-24
npx wrangler@3 pages deploy dist --project-name paivanlounas --branch main
```

## Data
- `data/registry_helsinki.json` – 3 233 lounaspaikkaa (Oiva + OpenStreetMap + ketjut), rakennetaan `pipeline/build_registry.py`:llä.
- Oiva / Ruokavirasto, Helsingin kaupunki (osoitteet, kaupunginosat, CC BY 4.0), © OpenStreetMapin tekijät (ODbL).
- lounaat.infon tietoja ei käytetä.

## Website discovery
`pipeline/find_websites.py data/registry_helsinki.json data/websites_found.json` tries likely domains (name.fi, name.com, ravintola-name.fi …) for venues without a website and keeps a site only if its front page shows the venue's street or postal code and its name. Results were merged into the registry (field `website_found: "guess"`).

## Indeksivahti (T06)
Build kirjoittaa `dist/data/index_watch.json`:n (indeksoitavat sivut nyt / edellinen julkaistu sivukartta, tiedostot, ohjaukset). Savutesti estää koodimuutoksen julkaisun (push), jos indeksoitavia sivuja on yli 10 % vähemmän kuin edellisessä julkaisussa, ja kaikki julkaisut, jos robots.txt kieltää koko sivun. Listojen ajossa (ajastus, aamuvahti) pudotus antaa vain varoituksen, koska se tulee datasta (esim. joulun suljetut paikat), eikä eilisiä listoja saa jäädä verkkoon. Paikallinen testi: `LOUNAS_INDEX_WATCH=block`. Estetty build ei korvaa tallennettua tilaa (`data/lastmod.json`), joten seuraava ajo vertaa samaan julkaistuun sivukarttaan. Vertailukohta tallennetaan omaan välimuistiinsa (`sitemap-`) vasta onnistuneen julkaisun jälkeen (9.12.), joten myöskään savutestin tai laatuportin pysäyttämä ajo ei muuta sitä. Branun päättämä pudotus: `LOUNAS_INDEX_DROP_OK: "1"` daily.yml:n build-askeleeseen yhdeksi ajoksi. Varoitukset: tiedostoja ≥ 15 000 (Cloudflare Pages -raja 20 000), ohjauksia ≥ 1 600 (raja 2 000).

## Kuluvahti (T04)
Jokainen tekoälyvaihe (`ai_reader`, `ai_info`, `find_sites_ai`) kirjaa kulunsa päiväkirjaan `data/ai_spend.json` (`pipeline/ai_spend.py`, Suomen päivä). Kirja on omassa Actions-välimuistissaan (`ai-spend-*`), ja se tallennetaan jokaisen main-ajon jälkeen, myös kaatuneen. Laatuportti kirjoittaa status.json:iin päivän ja kuukauden kokonaiskulun (`ai_usd_day`, `ai_usd_month`, `ai_usd_cap_month`, `ai_usd_parts`) ja avaa yhden issuen päivässä, jos päivän kulu ylittää 2 $ (`LOUNAS_AI_DAY_ALERT`), ja yhden kuukaudessa, jos kuukausi ylittää 55 $ (`LOUNAS_AI_MONTH_CAP`, L-016). test/**-haarat eivät aja verkkosivujen etsijää, eikä niiden kulu tallennu kirjaan.

## Kuukausikatto ajossa (T38)
Kuluvahti (T04) ei enää vain hälytä: `ai_spend.allowed()` pysäyttää uuden tekoälykulun, kun kuukausi lähestyy kattoa (L-016: "kun katto tulee vastaan, laajennuksen etsijä pysähtyy ensin ja perusajo viimeisenä"). Verkkosivujen etsijä (`find_sites_ai.py`) ei aja, kun sen oma kuukausiosuus (23 $, `LOUNAS_AI_SITES_SHARE`) on käytetty tai kuukausi on 80 %:ssa katosta (44 $). Lounastiedot (`ai_info.py`) lukevat vain välimuistista, kun kuukausi ylittää 55 $. Lounaslistojen lukija (`ai_reader.py`) ei pysähdy tässä, koska tyhjä päivä on pahempi kuin ylitys: katon ylitys avaa issuen ja päätös on Branun. Välimuistissa olevat lukemat ovat ilmaisia kaikissa vaiheissa. Rikkinäinen kirja päästää vaiheen läpi. Yhden ajon ohitus: `LOUNAS_AI_MONTH_GATE=off`. Kirja alkoi tyhjänä 10.12., joten joulukuun luku aliarvioi kulun, ja pysäytys tulee voimaan vasta, kun kirja on täyttynyt. Kaupunkikohtainen lukijakatto (09 E5) on vielä tekemättä (ennen Turkua, 21.12.).

## PWA vaihe 1 (T18, vain testihaarassa)
`build/manifest.webmanifest` (start_url `/?src=pwa`, standalone, kuvakkeet 192/512) on linkitetty vain sovellussivuilta (`/`, `/en/`). `build/sw.js` on pieni service worker ilman ilmoituksia: sivut verkko ensin, staattiset tiedostot välimuistista ja päivitys taustalla, `/api/*` ja muut sivustot koskemattomia. Sääntö "lista vain jos päivä = tänään": `/data/week.json` haetaan aina ensin verkosta, ja offline-tilassa tallennettu kopio palautetaan vain, jos sen `days` sisältää Suomen tämän päivän; muuten pyyntö epäonnistuu (väärä lista on pahempi kuin puuttuva). Asennusvinkki (app.js `installHint`) näkyy vasta käyttäjän oman tähtipainalluksen jälkeen, enintään kerran sivunlatausta kohti, ilman laskuria ja tallennusta; Chromessa `beforeinstallprompt`, iOS Safarissa ohje Jaa-painikkeesta. Tietosuojaselosteessa on yksi lause sovelluksen välimuistista (fi + en). Tuotantoon vasta T34:llä (Branun "tee").
