import { useCallback, useEffect, useMemo, useState } from 'react';
import { useLang }  from '../i18n/LanguageContext.jsx';
import { useTheme } from '../theme/ThemeContext.jsx';
import { LANG_LABEL } from '../i18n/strings.js';
import { API_BASE } from '../config.js';
import { translateLanding } from './strings.js';
import ThermalField from './ThermalField.jsx';
import { thermalRGB } from '../services/thermalColor.js';
import { BrandMark, SunIcon, MoonIcon } from '../components/Icons.jsx';

const MAP_URL      = '/';
const COMPARE_URL  = '/?compare=1';
const TRAINING_URL = '/?panel=training';

// The one public contact on the page, chosen by the founders on 1 Dec 2026.
// The 5–10 minute feedback call (section 11) and the cover link both reach it.
const CONTACT_EMAIL = 'sbatuhankale@gmail.com';

// Names are the same in both languages, so they live here; the roles are
// translated. Order and titles as the founders gave them on 1 Dec 2026.
const TEAM = [
  { name: 'Batuhan Kale',      role: 'roleCofounder' },
  { name: 'Alperen İşbaşaran', role: 'roleCofounder' },
];

// Published third-party results — see the header of strings.js. Nothing here
// is a ThermalSense measurement.
const SOURCES = {
  nasaFlight: 'https://www.nasa.gov/news-release/nasa-experiment-explores-using-thermals-to-extend-uav-endurance/',
  nasaSim:    'https://ntrs.nasa.gov/citations/20050041655',
  autosoar:   'https://doi.org/10.1002/rob.21747',
};

// Bibliography. Citations are bibliographic data, identical in both languages,
// so they live here rather than in strings.js; the headings around them are
// translated. The soaring entries were checked against their publisher or
// index on 17 Nov 2026, the market and Babadağ entries on 1 Dec 2026 — add a
// new one only with a resolvable link.
const REFS = [
  { cite: 'Allen, M. J. (2005). Autonomous Soaring for Improved Endurance of a Small Uninhabited Air Vehicle. 43rd AIAA Aerospace Sciences Meeting. NASA NTRS 20050041655.',
    href: 'https://ntrs.nasa.gov/citations/20050041655' },
  { cite: 'NASA (2005). NASA Experiment Explores Using Thermals to Extend UAV Endurance. NASA Dryden press release.',
    href: SOURCES.nasaFlight },
  { cite: 'Allen, M. J., & Lin, V. (2007). Guidance and Control of an Autonomous Soaring UAV. NASA/TM-2007-214611.',
    href: 'https://ntrs.nasa.gov/citations/20070022339' },
  { cite: 'Edwards, D. J., & Silberberg, L. M. (2010). Autonomous Soaring: The Montague Cross-Country Challenge. Journal of Aircraft, 47(5), 1763–1769.',
    href: 'https://doi.org/10.2514/1.C000287' },
  { cite: 'Depenbusch, N. T., Bird, J. J., & Langelaan, J. W. (2018). The AutoSOAR autonomous soaring aircraft, part 2: Hardware implementation and flight results. Journal of Field Robotics, 35(4).',
    href: SOURCES.autosoar },
  { cite: 'Tabor, S., Guilliard, I., & Kolobov, A. (2018). ArduSoar: An Open-Source Thermalling Controller for Resource-Constrained Autopilots. arXiv:1802.08215.',
    href: 'https://arxiv.org/abs/1802.08215' },
  { cite: 'Lenschow, D. H., & Stephens, P. L. (1980). The role of thermals in the convective boundary layer. Boundary-Layer Meteorology, 19, 509–532.',
    href: 'https://doi.org/10.1007/BF00122351' },
  { cite: 'Ákos, Z., Nagy, M., & Vicsek, T. (2008). Comparing bird and human soaring strategies. PNAS, 105(11), 4139–4143.',
    href: 'https://doi.org/10.1073/pnas.0707711105' },
  { cite: 'Intel Market Research (2026). UAV Software Market, report IMR-63786. Published 17 August 2026.',
    href: 'https://www.intelmarketresearch.com/uav-software-market-63786' },
  { cite: '360iResearch (2026). Drone Flight Planning Software Market — Global Forecast 2026–2032. Published 13 January 2026.',
    href: 'https://www.giiresearch.com/report/ires1944875-drone-flight-planning-software-market-by-platform.html' },
  { cite: 'Sözcü (2023). Babadağ’da rekor yamaç paraşütü uçuşu. 17 Kasım 2023.',
    href: 'https://www.sozcu.com.tr/babadagda-rekor-yamac-parasutu-ucusu-wp7864502' },
];

// Chronology (appendix): how thermal prediction got where it is, one row per
// published step. Each row's text is `tl<id>T` / `tl<id>` in strings.js; the
// sources are bibliographic and identical in both languages. A source with a
// `cite` is new to the bibliography and is appended to it; one without must
// already be in REFS (a dev build warns otherwise). Every link was opened on
// 20 Nov 2026. Results quoted in the text are the publications' own. Only the
// `us` row is ThermalSense, and it points at the product section and the
// horizon table rather than carrying figures of its own.
const TRACK_KEY = {
  physics: 'tlTrackPhysics', onboard: 'tlTrackOnboard', data: 'tlTrackData',
  weather: 'tlTrackWeather', us: 'tlTrackUs',
};
const TIMELINE = [
  { id: 'Lenschow', year: 1980, track: 'physics', src: [
    { short: 'Lenschow & Stephens 1980 · Boundary-Layer Meteorology', href: 'https://doi.org/10.1007/BF00122351' }] },
  { id: 'Wharington', year: 1998, track: 'onboard', src: [
    { short: 'Wharington & Herszberg 1998 · ICAS', href: 'https://www.icas.org/icas_archive/ICAS1998/ABSTRACTS/371.HTM',
      cite: 'Wharington, J., & Herszberg, I. (1998). Control of High Endurance Unmanned Air Vehicle. 21st Congress of the International Council of the Aeronautical Sciences (ICAS), Melbourne.' }] },
  { id: 'Nasa', year: 2005, track: 'onboard', src: [
    { short: 'NASA Dryden 2005', href: SOURCES.nasaFlight }] },
  { id: 'Rl2016', year: 2016, track: 'onboard', src: [
    { short: 'Reddy et al. 2016 · PNAS', href: 'https://pmc.ncbi.nlm.nih.gov/articles/PMC4995969/',
      cite: 'Reddy, G., Celani, A., Sejnowski, T. J., & Vergassola, M. (2016). Learning to soar in turbulent environments. PNAS, 113(33), E4877–E4884.' }] },
  { id: 'Rl2018', year: 2018, track: 'onboard', src: [
    { short: 'Reddy et al. 2018 · Nature', href: 'https://doi.org/10.1038/s41586-018-0533-0',
      cite: 'Reddy, G., Wong-Ng, J., Celani, A., Sejnowski, T. J., & Vergassola, M. (2018). Glider soaring via reinforcement learning in the field. Nature, 562, 236–239.' }] },
  { id: 'Autopilot', year: 2018, track: 'onboard', src: [
    { short: 'Tabor et al. 2018 · ArduSoar', href: 'https://arxiv.org/abs/1802.08215' },
    { short: 'Guilliard et al. 2018 · POMDP', href: 'https://arxiv.org/abs/1805.09875',
      cite: 'Guilliard, I., Rogahn, R., Piavis, J., & Kolobov, A. (2018). Autonomous Thermalling as a Partially Observable Markov Decision Process. arXiv:1805.09875.' },
    { short: 'Depenbusch et al. 2018 · AutoSOAR', href: SOURCES.autosoar }] },
  { id: 'Storks', year: 2019, track: 'data', src: [
    { short: 'Scacco et al. 2019 · R. Soc. Open Sci.', href: 'https://doi.org/10.1098/rsos.181440',
      cite: 'Scacco, M., Flack, A., Duriez, O., Wikelski, M., & Safi, K. (2019). Static landscape features predict uplift locations for soaring birds across Europe. Royal Society Open Science, 6(1), 181440.' }] },
  { id: 'Soarnet', year: 2021, track: 'data', src: [
    { short: 'Tallman 2021 · Cal Poly MS thesis', href: 'https://digitalcommons.calpoly.edu/theses/2339/',
      cite: 'Tallman, J. T. (2021). SOARNET, Deep Learning Thermal Detection for Free Flight. MS thesis, California Polytechnic State University, San Luis Obispo.' }] },
  { id: 'Xc', year: 2023, track: 'onboard', src: [
    { short: 'Notter et al. 2023 · J. Guidance, Control, and Dynamics', href: 'https://doi.org/10.2514/1.G006746',
      cite: 'Notter, S., Schimpf, F., Müller, G., & Fichter, W. (2023). Hierarchical Reinforcement Learning Approach for Autonomous Cross-Country Soaring. Journal of Guidance, Control, and Dynamics, 46(1), 114–126.' }] },
  { id: 'Graphcast', year: 2023, track: 'weather', src: [
    { short: 'Lam et al. 2023 · Science', href: 'https://doi.org/10.1126/science.adi2336',
      cite: 'Lam, R., et al. (2023). Learning skillful medium-range global weather forecasting. Science, 382(6677), 1416–1421.' }] },
  { id: 'Dayclass', year: 2024, track: 'data', src: [
    { short: 'Schnieder 2024 · Smart Cities', href: 'https://doi.org/10.3390/smartcities7010007',
      cite: 'Schnieder, M. (2024). Using Explainable Artificial Intelligence (XAI) to Predict the Influence of Weather on the Thermal Soaring Capabilities of Sailplanes for Smart City Applications. Smart Cities, 7(1), 163–178.' }] },
  { id: 'Hotspots', year: 2024, track: 'data', src: [
    { short: 'WeGlide 2024', href: 'https://magazine.weglide.org/thermal-hotspots-gliding-copilot-weglide/',
      cite: 'Rieger, J. (2024). NEW | Thermal Hotspots in WeGlide Copilot. WeGlide Magazine, 26 May 2024.' },
    { short: 'thermal.kk7.ch', href: 'https://thermal.kk7.ch/',
      cite: 'von Känel, M. thermal.kk7.ch — thermal and hotspot maps from IGC flight logs. Website, accessed 20 November 2026.' }] },
  { id: 'Vulture', year: 2024, track: 'onboard', src: [
    { short: 'Flato et al. 2024 · Nature Communications', href: 'https://doi.org/10.1038/s41467-024-48670-x',
      cite: 'Flato, Y., Harel, R., Tamar, A., Nathan, R., & Beatus, T. (2024). Revealing principles of autonomous thermal soaring in windy conditions using vulture-inspired deep reinforcement-learning. Nature Communications, 15, 4942.' }] },
  { id: 'Stormcast', year: 2024, track: 'weather', src: [
    { short: 'Pathak et al. 2024 · StormCast', href: 'https://arxiv.org/abs/2408.10958',
      cite: 'Pathak, J., et al. (2024). Kilometer-Scale Convection Allowing Model Emulation using Generative Diffusion Modeling. arXiv:2408.10958.' }] },
  { id: 'Aifs', year: 2025, track: 'weather', src: [
    { short: 'ECMWF, 25 Feb 2025', href: 'https://www.ecmwf.int/en/about/media-centre/news/2025/ecmwfs-ai-forecasts-become-operational',
      cite: 'ECMWF (2025). ECMWF’s AI forecasts become operational. News item, 25 February 2025.' },
    { short: 'ECMWF, 1 Jul 2025', href: 'https://www.ecmwf.int/en/about/media-centre/news/2025/ecmwfs-ensemble-ai-forecasts-become-operational',
      cite: 'ECMWF (2025). ECMWF’s ensemble AI forecasts become operational. News item, 1 July 2025.' }] },
  { id: 'Les', year: 2025, track: 'physics', src: [
    { short: 'Esclapez et al. 2025 · DALES on GPU', href: 'https://arxiv.org/abs/2502.20412',
      cite: 'Esclapez et al. (2025). Accelerating the Dutch Atmospheric Large-Eddy Simulation (DALES) model with OpenACC. arXiv:2502.20412.' }] },
  { id: 'Paragliders', year: 2026, track: 'data', src: [
    { short: 'Hernández-Aguayo et al. 2026 · arXiv', href: 'https://arxiv.org/abs/2608.00241',
      cite: 'Hernández-Aguayo, C., Cristelli, M., & Benzaquen, M. (2026). From Flight Logs to Atmospheric Science: Paragliders as Convection Sensors for Identifying Thermal Predictors. arXiv:2608.00241.' }] },
  { id: 'Us', year: 2026, track: 'us', src: [
    { key: 'navProduct', href: '#product' },
    { key: 'navHorizon', href: '#horizon' }] },
];

// The bibliography: REFS, then each chronology source new to it, in order.
const BIBLIOGRAPHY = [
  ...REFS,
  ...TIMELINE.flatMap(e => e.src).filter(s => s.cite).map(({ cite, href }) => ({ cite, href })),
];
if (import.meta.env?.DEV) {
  const known = new Set(BIBLIOGRAPHY.map(r => r.href));
  const loose = TIMELINE.flatMap(e => e.src).filter(s => !s.key && !known.has(s.href));
  if (loose.length) console.warn('[landing] chronology sources missing from the bibliography:', loose.map(s => s.href).join(', '));
}

// ThermalSense's own scores, within-(day, cell, hour) micro AUC:
// `python -m evaluation.evaluate --variant base --by-hour`, run 16 Nov 2026 on
// the 6 Nov 2026 buffer minus its invented-weather rows (CLAUDE.md). The CIs
// are quoted in strings.js scoreMeta; change both together.
const SCORES = [
  { key: 'rowTerrain', value: 0.525 },
  { key: 'rowSun',     value: 0.551 },
  { key: 'rowModel',   value: 0.570, emphasis: true },
  { key: 'rowIberia',  value: 0.611, emphasis: true },
  { key: 'rowAlps',    value: 0.612, emphasis: true },
];

// Forecast ledger, GET /verification/summary?days=30 on the live node, read
// 19 Nov 2026 (rules_version 1). [value, lo, hi]; n = within_served.forecasts,
// the forecasts that had traffic to score against. pooled = pooled_served,
// hit = hit_rate (chance 0.2), within = within_served. 360 was added to
// LEDGER_HORIZONS_MIN on 17 Nov and had 8 such forecasts at this reading —
// too few to print a number, so it stays "being measured" and shows only n.
// The cover's 0.69–0.72 (proof3Fig) is the pooled range from 15 min to 2 h.
const HORIZONS = [
  { min: 15,  pooled: [0.694, 0.664, 0.726], hit: [0.242, 0.211, 0.277], within: [0.530, 0.502, 0.557], n: 277 },
  { min: 30,  pooled: [0.711, 0.668, 0.748], hit: [0.243, 0.209, 0.285], within: [0.519, 0.485, 0.549], n: 204 },
  { min: 60,  pooled: [0.718, 0.669, 0.754], hit: [0.198, 0.161, 0.239], within: [0.454, 0.400, 0.504], n: 145 },
  { min: 120, pooled: [0.696, 0.639, 0.738], hit: [0.196, 0.149, 0.249], within: [0.494, 0.436, 0.545], n: 86 },
  { min: 180, pooled: [0.578, 0.508, 0.666], hit: [0.181, 0.123, 0.254], within: [0.497, 0.425, 0.561], n: 51 },
  { min: 360, pending: true, n: 8 },
];

// Competition matrix: one column per product — never a group of them (İsmet
// Bey, 1 Dec 2026). One row per question, each cell a strings.js key. Claims
// about other products are limited to what their own pages and publications
// show; "none found" is the honest form of "they do not have it", and a cell
// we could not verify is a dash.
const CMP_COLS = ['cmpColUs', 'cmpColSkysight', 'cmpColTopmeteo', 'cmpColWindy', 'cmpColWeglide', 'cmpColKk7', 'cmpColArdusoar'];
const CMP_ROWS = [
  ['cmpRowWhat',  ['cmpWhatUs', 'cmpWhatSoar', 'cmpWhatSoar', 'cmpWhatNwp', 'cmpWhatHotspot', 'cmpWhatKk7', 'cmpWhatOnboard']],
  ['cmpRowToday', ['cmpYes', 'cmpYes', 'cmpYes', 'cmpYes', 'cmpTodayClim', 'cmpTodayClim', 'cmpTodayOnboard']],
  ['cmpRowRes',   ['cmpResUs', 'cmpResNwp', 'cmpResNwp', 'cmpResNwp', 'cmpDash', 'cmpDash', 'cmpResOnboard']],
  ['cmpRowLearn', ['cmpLearnUs', 'cmpLearnNone', 'cmpLearnNone', 'cmpLearnNone', 'cmpLearnHotspot', 'cmpLearnKk7', 'cmpLearnOnboard']],
  ['cmpRowAudit', ['cmpAuditUs', 'cmpAuditNone', 'cmpAuditNone', 'cmpAuditNone', 'cmpAuditNone', 'cmpAuditNone', 'cmpDash']],
  ['cmpRowUser',  ['cmpUserUs', 'cmpUserSoar', 'cmpUserSoar', 'cmpUserNwp', 'cmpUserPilot', 'cmpUserPilot', 'cmpUserOnboard']],
  ['cmpRowPrice', ['cmpPriceUs', 'cmpPriceSkysight', 'cmpPriceTopmeteo', 'cmpPriceNwp', 'cmpDash', 'cmpPriceKk7', 'cmpPriceOnboard']],
];

// Market: three software-market cards. Figures and their sources are in
// strings.js; the old platform-market TAM is gone on purpose.
const MARKET = ['tam', 'sam', 'som'];

// Milestones, oldest first. `trl` is our own assessment (msMeta says so):
// `now` marks today's level, `target` the level a milestone aims for.
const MILESTONES = [
  { id: 'Live',    done: true },
  { id: 'Ledger',  done: true, trl: { n: 5, now: true } },
  { id: 'Terrain', done: true },
  { id: 'Turkey' },
  { id: 'Field',   trl: { n: 6 } },
  { id: 'Uav',     trl: { n: 7 } },
];

// Business model canvas: the classic nine blocks, laid out on a grid by
// `area` (landing.css). Every item list is a hypothesis (bmcIntro).
const BMC = [
  { key: 'bmcPartners',   area: 'kp' },
  { key: 'bmcActivities', area: 'ka' },
  { key: 'bmcResources',  area: 'kr' },
  { key: 'bmcValue',      area: 'vp', em: true },
  { key: 'bmcRelations',  area: 'cr' },
  { key: 'bmcChannels',   area: 'ch' },
  { key: 'bmcSegments',   area: 'cs' },
  { key: 'bmcCosts',      area: 'co' },
  { key: 'bmcRevenue',    area: 're' },
];

// Organisations we want to talk to (Tolga, 1 Dec 2026). Targets, not
// partners: partnersNote says there is no agreement yet.
const PARTNER_GROUPS = ['pgField', 'pgCivil', 'pgSecurity', 'pgIndustry'];

// Reference points on the flight-time curve, both from the publications above.
// AutoSOAR: ~3 h climbing of 7.8 h engaged. NASA simulation: 2 h -> 8.6 h is a
// 4.3x multiplier, which 1/(1-f) reaches at f = 1 - 1/4.3.
const REF_AUTOSOAR = 3 / 7.8;
const REF_NASA     = 1 - 2 / 8.6;
const F_MAX = 0.8;

// The page puts the hook first (founder's call, 1 Dec 2026: the most
// persuasion for the least scrolling): cover with the idea in one picture,
// how it works, product, use cases, market, competition, then team,
// milestones, business model canvas and the call. İsmet Bey's deck order
// (team and milestones second) is for the slide deck, not this page.
const SECTIONS = ['solution', 'product', 'uses', 'market', 'competition', 'team', 'model', 'contact'];
const NAV_KEY = {
  team: 'navTeam', solution: 'navSolution', product: 'navProduct', uses: 'navUses',
  market: 'navMarket', competition: 'navCompete', model: 'navModel', contact: 'navContact',
};

/**
 * How many thermals the feed is marking right now — the one live number on the
 * page. null means "leave the line out": a page making a case must never look
 * broken because the API is busy.
 */
function useActiveThermals() {
  const [count, setCount] = useState(null);
  useEffect(() => {
    const ctl = new AbortController();
    const timer = setTimeout(() => ctl.abort(), 6000);
    fetch(`${API_BASE}/thermals/active`, { signal: ctl.signal })
      .then(res => (res.ok ? res.json() : null))
      .then(data => { if (Array.isArray(data?.thermals)) setCount(data.thermals.length); })
      .catch(() => { /* leave the line out */ })
      .finally(() => clearTimeout(timer));
    return () => { clearTimeout(timer); ctl.abort(); };
  }, []);
  return count;
}

/**
 * The appendix sits in closed <details>. A link to something inside one
 * (#horizon from the chronology, or a shared URL) opens it first, since a
 * closed panel's content has no box to scroll to. A click opens it before the
 * browser scrolls, which also covers a link to the hash already in the URL
 * (no hashchange); a loaded or typed URL opens it and then scrolls.
 */
function useOpenTargetDetails() {
  useEffect(() => {
    const open = id => {
      const el = id ? document.getElementById(id) : null;
      const panel = el?.closest('details');
      if (!panel || panel.open) return null;
      panel.open = true;
      return el;
    };
    const fromUrl = () => {
      const el = open(decodeURIComponent(window.location.hash.slice(1)));
      if (el) requestAnimationFrame(() => el.scrollIntoView());
    };
    const onClick = e => {
      const a = e.target.closest?.('a[href^="#"]');
      if (a) open(decodeURIComponent(a.getAttribute('href').slice(1)));
    };
    fromUrl();
    window.addEventListener('hashchange', fromUrl);
    document.addEventListener('click', onClick);
    return () => {
      window.removeEventListener('hashchange', fromUrl);
      document.removeEventListener('click', onClick);
    };
  }, []);
}

export default function Landing() {
  const { lang, toggleLang, locale, t: tApp } = useLang();
  const { theme, toggleTheme } = useTheme();
  const t = useCallback((key, vars) => translateLanding(lang, key, vars), [lang]);
  const live = useActiveThermals();
  useOpenTargetDetails();

  useEffect(() => {
    document.title = t('docTitle');
    document.documentElement.lang = lang;
  }, [t, lang]);

  const num = useCallback(
    (v, digits = 1) => v.toLocaleString(locale, { minimumFractionDigits: digits, maximumFractionDigits: digits }),
    [locale],
  );

  const langLabel  = lang === 'tr' ? tApp('switchToEnglish') : tApp('switchToTurkish');
  const themeLabel = theme === 'dark' ? tApp('switchToLight') : tApp('switchToDark');
  const mailto = `mailto:${CONTACT_EMAIL}?subject=${encodeURIComponent(t('contactSubject'))}`;

  return (
    <>
      <a className="skip" href="#main">{t('skipToContent')}</a>

      <header className="pitch-top">
        <div className="wrap nav">
          <a className="brand" href="#cover"><BrandMark className="brand-mark" size={22} />ThermalSense</a>
          <nav className="nav-links" aria-label={t('navLabel')}>
            {SECTIONS.map(id => <a key={id} href={`#${id}`}>{t(NAV_KEY[id])}</a>)}
          </nav>
          <div className="nav-tools">
            <button type="button" className="tool" onClick={toggleLang} title={langLabel} aria-label={langLabel}>
              {LANG_LABEL[lang]}
            </button>
            <button type="button" className="tool" onClick={toggleTheme} title={themeLabel} aria-label={themeLabel}>
              {theme === 'dark' ? <SunIcon /> : <MoonIcon />}
            </button>
            <a className="btn primary small" href={MAP_URL}>{t('openMapShort')}</a>
          </div>
        </div>
      </header>

      <main id="main">
        {/* Cover: the whole idea on one screen — the claim, the picture of it
            (blind search against a map), the live count and both actions. */}
        <section className="slide cover tone-sky" id="cover" aria-labelledby="cover-h">
          <div className="wrap cover-grid">
            <div className="cover-head">
              <p className="eyebrow">{t('eyebrow')}</p>
              <h1 id="cover-h" className="cover-title">
                <span className="thin">{t('coverA')}</span>
                <span className="bold">{t('coverB')}</span>
              </h1>
            </div>
            <div className="cover-copy">
              <p className="lede">{t('coverLede')}</p>
              <div className="actions">
                <a className="btn primary" href={MAP_URL}>{t('openMap')}</a>
                <a className="btn quiet" href="#contact">{t('coverCta')}</a>
              </div>
              <p className="status">
                <span className="live-dot on" aria-hidden="true" />
                {live > 0 ? t('liveNow', { n: live }) : t('coverStatus')}
              </p>
            </div>
            <div className="cover-visual"><SearchFigure t={t} /></div>
            <dl className="cover-proof">
              {[1, 2, 3].map(i => (
                <div key={i}>
                  <dt>{t(`proof${i}Fig`)}</dt>
                  <dd>{t(`proof${i}`)}</dd>
                </div>
              ))}
            </dl>
            {/* "Twice as long" is the published range, not our measurement:
                this note is what keeps the headline honest. Never drop it. */}
            <p className="meta cover-note">{t('coverNote')}</p>
          </div>
          <HeatBand />
        </section>

        {/* How it works: the problem in one line, three steps, the published evidence */}
        <section className="slide" id="solution" aria-labelledby="solution-h">
          <div className="wrap">
            <h2 id="solution-h">{t('solTitle')}</h2>
            <p className="intro">{t('solIntro')}</p>
            <ol className="modes">
              {[1, 2, 3].map(i => (
                <li key={i} className={i === 2 ? 'ai' : undefined}>
                  <span className="mode-n">{i}</span>
                  <h3>{t(`sol${i}`)}</h3>
                  <p>{t(`sol${i}Text`)}</p>
                </li>
              ))}
            </ol>
            <h3 className="sub">{t('evTitle')}</h3>
            <p className="meta ev-intro">{t('evIntro')}</p>
            <div className="evidence">
              <Evidence fig={t('ev1Fig')} who={t('ev1Who')} href={SOURCES.nasaFlight} src={t('evSource')}>{t('ev1Text')}</Evidence>
              <Evidence fig={t('ev2Fig')} who={t('ev2Who')} href={SOURCES.nasaSim} src={t('evSource')}>{t('ev2Text')}</Evidence>
              <Evidence fig={t('ev3Fig')} who={t('ev3Who')} href={SOURCES.autosoar} src={t('evSource')}>{t('ev3Text')}</Evidence>
            </div>
          </div>
        </section>

        {/* 06 — product */}
        <section className="slide tone-night" id="product" aria-labelledby="product-h">
          <div className="wrap">
            <h2 id="product-h">{t('prodTitle')}</h2>
            <p className="intro">{t('prodIntro')}</p>
            <figure className="field-figure">
              <ThermalField t={t} />
              <figcaption>{t('simCaption')}</figcaption>
            </figure>
            {/* What the user gets, not how it is built: grid sizes and feed
                volumes belong in the appendix, if anywhere. */}
            <dl className="facts three">
              {[1, 2, 3].map(i => (
                <Fact key={i} figure={t(`fact${i}Fig`)} unit={t(`fact${i}Unit`)}>{t(`fact${i}Text`)}</Fact>
              ))}
            </dl>
            <div className="demo-call">
              <div>
                <h3>{t('demoTitle')}</h3>
                <p>{t('demoText')}</p>
              </div>
              <a className="btn primary" href={COMPARE_URL}>{t('openCompare')}</a>
            </div>
          </div>
        </section>

        {/* 07 — use cases: personas, then who uses it, civil before public safety */}
        <section className="slide" id="uses" aria-labelledby="uses-h">
          <div className="wrap">
            <h2 id="uses-h">{t('usesTitle')}</h2>
            <p className="intro">{t('usesIntro')}</p>
            <div className="personas">
              {[1, 2, 3].map(i => (
                <article key={i} className={`persona p${i}`}>
                  <h3>{t(`per${i}`)}</h3>
                  <dl>
                    <dt>{t('perWho')}</dt><dd>{t(`per${i}Who`)}</dd>
                    <dt>{t('perNeed')}</dt><dd>{t(`per${i}Need`)}</dd>
                    <dt>{t('perGets')}</dt><dd className="gets">{t(`per${i}Gets`)}</dd>
                  </dl>
                  {i === 3 && <p className="meta persona-note">{t('per3Note')}</p>}
                </article>
              ))}
            </div>
            <div className="segments">
              <Segment title={t('segCivil')} items={t('segCivilItems')} />
              <Segment title={t('segPublic')} items={t('segPublicItems')} secondary />
            </div>
            <p className="meta seg-note">{t('segNote')}</p>
          </div>
        </section>

        {/* 08 — market: software, not platforms */}
        <section className="slide tone-sky" id="market" aria-labelledby="mkt-h">
          <div className="wrap">
            <h2 id="mkt-h">{t('mktTitle')}</h2>
            <p className="intro">{t('mktIntro')}</p>
            <dl className="market">
              {MARKET.map(k => (
                <div key={k} className={`mkt ${k}`}>
                  <dt>
                    <span className="mkt-label">{t(`${k}Label`)}</span>
                    <span className="mkt-fig">{t(`${k}Fig`)}</span>
                    <span className="mkt-what">{t(`${k}What`)}</span>
                  </dt>
                  <dd>{t(`${k}Text`)}</dd>
                </div>
              ))}
            </dl>
            <p className="reading">{t('mktPlayers')}</p>
            <p className="meta">{t('mktMeta')}</p>
          </div>
        </section>

        {/* 09 — competition, one column per product, then our edge */}
        <section className="slide" id="competition" aria-labelledby="cmp-h">
          <div className="wrap">
            <h2 id="cmp-h">{t('cmpTitle')}</h2>
            <p className="intro">{t('cmpIntro')}</p>
            <div className="table-scroll" tabIndex={0} role="region" aria-labelledby="cmp-h">
              <table className="matrix">
                <caption className="sr-only">{t('cmpTitle')}</caption>
                <thead>
                  <tr>
                    <td />
                    {CMP_COLS.map((c, i) => <th key={c} scope="col" className={i === 0 ? 'us' : undefined}>{t(c)}</th>)}
                  </tr>
                </thead>
                <tbody>
                  {CMP_ROWS.map(([row, cells]) => (
                    <tr key={row}>
                      <th scope="row">{t(row)}</th>
                      {cells.map((c, i) => (
                        <td key={i} className={[i === 0 ? 'us' : '', c === 'cmpYes' ? 'yes' : '', c === 'cmpDash' ? 'dash' : ''].join(' ').trim() || undefined}>
                          {t(c)}
                        </td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <p className="meta cmp-note">{t('cmpNote')}</p>
            <h3 className="sub">{t('advTitle')}</h3>
            <div className="notes">
              {[1, 2, 3].map(i => <div key={i}><h3>{t(`adv${i}`)}</h3><p>{t(`adv${i}Text`)}</p></div>)}
            </div>
          </div>
        </section>

        {/* Team */}
        <section className="slide compact" id="team" aria-labelledby="team-h">
          <div className="wrap split">
            <div>
              <h2 id="team-h">{t('teamTitle')}</h2>
              <p className="intro">{t('teamIntro')}</p>
            </div>
            <ul className="team">
              {TEAM.map(p => (
                <li key={p.name}>
                  <span className="team-name">{p.name}</span>
                  <span className="team-role">{t(p.role)}</span>
                </li>
              ))}
            </ul>
          </div>
        </section>

        {/* Milestones, on the night tone */}
        <section className="slide tone-night" id="milestones" aria-labelledby="ms-h">
          <div className="wrap">
            <h2 id="ms-h">{t('msTitle')}</h2>
            <ol className="milestones">
              {MILESTONES.map(m => (
                <li key={m.id} className={m.done ? 'done' : undefined}>
                  <span className="ms-when">{t(`ms${m.id}When`)}{m.done && <> · {t('roadDone')}</>}</span>
                  <h3>{t(`ms${m.id}`)}</h3>
                  <p>{t(`ms${m.id}Text`)}</p>
                  {m.trl && (
                    <p className={`trl${m.trl.now ? ' now' : ''}`}>
                      {t(m.trl.now ? 'trlNow' : 'trlTarget', { n: m.trl.n })}
                    </p>
                  )}
                </li>
              ))}
            </ol>
            <p className="meta">{t('msMeta')}</p>
          </div>
        </section>

        {/* 10 — business model canvas */}
        <section className="slide" id="model" aria-labelledby="bmc-h">
          <div className="wrap">
            <h2 id="bmc-h">{t('bmcTitle')}</h2>
            <p className="intro">{t('bmcIntro')}</p>
            <div className="bmc">
              {BMC.map(b => (
                <section key={b.key} className={`bmc-block ${b.area}${b.em ? ' em' : ''}`} aria-label={t(`${b.key}T`)}>
                  <h3>{t(`${b.key}T`)}</h3>
                  <ul>{t(b.key).map(item => <li key={item}>{item}</li>)}</ul>
                </section>
              ))}
            </div>
          </div>
        </section>

        {/* 11 — the call: 5–10 minutes from pilots and engineers, and who we want to meet */}
        <section className="slide ask tone-heat" id="contact" aria-labelledby="contact-h">
          <div className="wrap">
            <div className="ask-box">
              <h2 id="contact-h">{t('contactTitle')}</h2>
              <p className="intro">{t('contactText')}</p>
              <div className="actions">
                <a className="btn primary" href={mailto}>{t('contactCta')}</a>
                <a className="btn quiet" href={MAP_URL}>{t('openMap')}</a>
              </div>
              <p className="contact-mail">{CONTACT_EMAIL}</p>
              <p className="contact-invest">{t('contactInvest')}</p>
            </div>
            <h3 className="sub">{t('partnersTitle')}</h3>
            <div className="partners">
              {PARTNER_GROUPS.map(g => (
                <div key={g}>
                  <h4>{t(g)}</h4>
                  <ul>{t(`${g}Items`).map(name => <li key={name}>{name}</li>)}</ul>
                </div>
              ))}
            </div>
            <p className="meta partners-note">{t('partnersNote')}</p>
          </div>
        </section>

        {/* Appendix — the measurements behind the pitch, closed until asked for */}
        <section className="appendix" id="appendix" aria-labelledby="app-h">
          <div className="wrap">
            <h2 id="app-h">{t('appTitle')}</h2>
            <p className="intro">{t('appIntro')}</p>

            <details className="app-panel" id="score">
              <summary><h3>{t('scoreTitle')}</h3></summary>
              <div className="app-body split score-split">
                <div>
                  <p>{t('scoreText')}</p>
                  <p className="reading">{t('scoreHonest')}</p>
                  <p className="meta">{t('scoreMeta')}</p>
                </div>
                <ScoreBars rows={SCORES} t={t} num={num} />
              </div>
            </details>

            <details className="app-panel" id="horizon">
              <summary><h3>{t('hzTitle')}</h3></summary>
              <div className="app-body">
                <p className="intro">{t('hzIntro')}</p>
                <HorizonTable t={t} num={num} />
                <p className="meta">{t('hzPending')}</p>
                <div className="honest">
                  <h3>{t('hzReadTitle')}</h3>
                  <p>{t('hzRead')}</p>
                </div>
                <p className="meta hz-meta">{t('hzMeta')}</p>
              </div>
            </details>

            <details className="app-panel" id="gain">
              <summary><h3>{t('gainTitle')}</h3></summary>
              <div className="app-body">
                <p className="intro">{t('gainIntro')}</p>
                <GainCalculator t={t} num={num} />
                <div className="honest">
                  <h3>{t('gainHonestTitle')}</h3>
                  <p>{t('gainHonest')}</p>
                </div>
              </div>
            </details>

            <details className="app-panel" id="field">
              <summary><h3>{t('tlTitle')}</h3></summary>
              <div className="app-body">
                <p className="intro">{t('tlIntro')}</p>
                <ol className="timeline">
                  {TIMELINE.map((e, i) => (
                    <li key={e.id} className={`tl-item ${e.track}`}>
                      {/* A year is printed once, on the first row that has it. */}
                      <p className="tl-year">{i > 0 && TIMELINE[i - 1].year === e.year ? '' : e.year}</p>
                      <div className="tl-body">
                        <p className="tl-track">{t(TRACK_KEY[e.track])}</p>
                        <h4>{t(`tl${e.id}T`)}</h4>
                        <p>{t(`tl${e.id}`)}</p>
                        <p className="tl-src">
                          {e.src.map(s => (s.key
                            ? <a key={s.href} href={s.href}>{t(s.key)} ↑</a>
                            : <a key={s.href} href={s.href} rel="noopener">{s.short} ↗</a>))}
                        </p>
                      </div>
                    </li>
                  ))}
                </ol>
                <h4 className="sub">{t('frTitle')}</h4>
                <div className="notes frontier">
                  <div><h5>{t('fr1')}</h5><p>{t('fr1Text')}</p></div>
                  <div><h5>{t('fr2')}</h5><p>{t('fr2Text')}</p></div>
                  <div><h5>{t('fr3')}</h5><p>{t('fr3Text')}</p></div>
                </div>
                <div className="honest">
                  <h4>{t('frGapTitle')}</h4>
                  <p>{t('frGap')}</p>
                </div>
                <p className="meta tl-meta">{t('tlMeta')}</p>
              </div>
            </details>

            <details className="app-panel refs" id="references">
              <summary><h3>{t('refTitle')}</h3></summary>
              <div className="app-body">
                <p className="intro">{t('refIntro')}</p>
                <ol className="ref-list">
                  {BIBLIOGRAPHY.map(r => (
                    <li key={r.href + r.cite.slice(0, 20)}>
                      {r.cite} <a href={r.href} rel="noopener">↗</a>
                    </li>
                  ))}
                </ol>
              </div>
            </details>

            <p className="app-more"><a href={TRAINING_URL}>{t('technical')} →</a></p>
          </div>
        </section>
      </main>

      <footer className="close">
        <div className="wrap">
          <p className="disclaimer">{t('disclaimer')}</p>
        </div>
      </footer>
    </>
  );
}

/**
 * The cover's ground: a strip of 50 m cells seen from above, coloured with the
 * map's own scale (services/thermalColor.js), so the page wears the product's
 * colours. Illustrative and fixed — a few hand-placed thermals, not a forecast
 * — and one circling track over the hottest cell, where an aircraft would
 * climb. The strip crops from the sides on a phone (`slice`), keeping cells
 * square and the hot centre in view.
 */
const BAND_COLS = 96;
const BAND_ROWS = 10;
const BAND_THERMALS = [
  [12, 6, 0.50, 4.0], [27, 3, 0.38, 3.5], [48, 7, 0.95, 4.5],
  [62, 3, 0.55, 3.5], [78, 6, 0.75, 4.0], [91, 2, 0.40, 3.0],
];
function HeatBand() {
  const cells = useMemo(() => {
    const out = [];
    for (let y = 0; y < BAND_ROWS; y++) {
      for (let x = 0; x < BAND_COLS; x++) {
        let p = 0.1 + 0.04 * Math.sin(x * 12.9898 + y * 78.233) ** 2;
        for (const [cx, cy, peak, s] of BAND_THERMALS) {
          p += peak * Math.exp(-((x - cx) ** 2 + (y - cy) ** 2) / (2 * s * s));
        }
        p = Math.min(1, p);
        const [r, g, b] = thermalRGB(p);
        // Rows fade in from the sky: the top of the strip is the horizon.
        const a = Math.min(1, 0.25 + (y / (BAND_ROWS - 1)) * 0.95);
        out.push({ x, y, fill: `rgb(${r},${g},${b})`, a });
      }
    }
    return out;
  }, []);
  const spiral = useMemo(() => {
    const pts = [];
    for (let a = 0; a <= Math.PI * 6; a += 0.2) {
      const r = 0.6 + a * 0.14;
      pts.push(`${(48.5 + r * Math.cos(a)).toFixed(2)},${(6.2 + r * Math.sin(a) * 0.8).toFixed(2)}`);
    }
    return pts.join(' ');
  }, []);
  return (
    <svg className="heat-band" viewBox={`0 0 ${BAND_COLS} ${BAND_ROWS}`} preserveAspectRatio="xMidYMax slice" aria-hidden="true" focusable="false">
      {cells.map(c => (
        <rect key={`${c.x}-${c.y}`} x={c.x} y={c.y} width="1.02" height="1.02" fill={c.fill} fillOpacity={c.a} />
      ))}
      <polyline points={spiral} className="hb-track" vectorEffect="non-scaling-stroke" />
    </svg>
  );
}

/** One column of the civil / public-safety split: who uses it, then what for. */
function Segment({ title, items, secondary }) {
  return (
    <div className={`segment${secondary ? ' secondary' : ''}`}>
      <h3>{title}</h3>
      <ul>
        {items.map(([who, what]) => (
          <li key={who}><strong>{who}</strong><span>{what}</span></li>
        ))}
      </ul>
    </div>
  );
}

/** Ledger results per horizon; a horizon with no result says so instead of a number. */
function HorizonTable({ t, num }) {
  const label = m => (m < 60 ? t('hzMin', { n: m }) : t('hzHour', { n: num(m / 60, 0) }));
  const auc = ([v, lo, hi]) => `${num(v, 2)} [${num(lo, 2)}–${num(hi, 2)}]`;
  const pct = ([v, lo, hi]) => `${t('pct', { n: Math.round(v * 100) })} [${Math.round(lo * 100)}–${Math.round(hi * 100)}]`;
  return (
    <div className="table-scroll">
      <table className="sources horizon">
        <caption className="sr-only">{t('hzTitle')}</caption>
        <thead>
          <tr>
            <th scope="col">{t('hzColHorizon')}</th>
            <th scope="col">{t('hzColPooled')}</th>
            <th scope="col">{t('hzColHit')}</th>
            <th scope="col">{t('hzColWithin')}</th>
            <th scope="col">{t('hzColN')}</th>
          </tr>
        </thead>
        <tbody>
          {HORIZONS.map(h => (
            <tr key={h.min} className={h.pending ? 'pending' : undefined}>
              <th scope="row">{label(h.min)}</th>
              {h.pending ? (
                <>
                  <td colSpan={h.n == null ? 4 : 3}>{t('hzPendingRow')}</td>
                  {h.n != null && <td className="num">{num(h.n, 0)}</td>}
                </>
              ) : (
                <>
                  <td className="num em">{auc(h.pooled)}</td>
                  <td className={`num${h.hit[1] > 0.2 ? ' above' : h.hit[2] < 0.2 ? ' below' : ''}`}>{pct(h.hit)}</td>
                  <td className="num">{auc(h.within)}</td>
                  <td className="num">{num(h.n, 0)}</td>
                </>
              )}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function Evidence({ fig, who, href, src, children }) {
  return (
    <article className="ev">
      <p className="ev-fig">{fig}</p>
      <h4>{who}</h4>
      <p>{children}</p>
      <a className="ev-src" href={href} rel="noopener">{src} ↗</a>
    </article>
  );
}

function Fact({ figure, unit, children }) {
  return (
    <div className="fact">
      <dt>
        <span className="fact-figure">{figure}</span>
        <span className="fact-unit">{unit}</span>
      </dt>
      <dd>{children}</dd>
    </div>
  );
}

/** Horizontal bars from the coin-toss line, so the eye reads the gap above 0.5. */
function ScoreBars({ rows, t, num }) {
  const lo = 0.5, hi = 0.65;
  return (
    <table className="bars">
      <caption className="sr-only">{t('scoreTitle')}</caption>
      <tbody>
        {rows.map(r => {
          const w = Math.max(0, (r.value - lo) / (hi - lo)) * 100;
          return (
            <tr key={r.key} className={r.emphasis ? 'em' : undefined}>
              <th scope="row">{t(r.key)}</th>
              <td className="bar-cell"><span className="bar" style={{ width: `${w}%` }} /></td>
              <td className="bar-val">{num(r.value, 3)}</td>
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}

/**
 * Blind spiral search against a search started from a prior map, drawn on the
 * same patch of ground. Schematic: the dot is "a thermal", not a measured one.
 */
function SearchFigure({ t }) {
  const spiral = useMemo(() => {
    const pts = [];
    for (let a = 0; a <= Math.PI * 7; a += 0.12) {
      const r = 4 + a * 3.4;
      pts.push(`${(60 + r * Math.cos(a)).toFixed(1)},${(60 + r * Math.sin(a)).toFixed(1)}`);
    }
    return pts.join(' ');
  }, []);
  // A 6x6 prior: warmer cells toward the thermal at (88, 34), in the map's
  // own colour scale, so the hero's picture is a small piece of the product.
  const cells = useMemo(() => {
    const out = [];
    for (let i = 0; i < 6; i++) for (let j = 0; j < 6; j++) {
      const cx = 10 + i * 20, cy = 10 + j * 20;
      const d = Math.hypot(cx - 88, cy - 34);
      const p = Math.max(0, 1 - d / 75);
      const [r, g, b] = thermalRGB(p);
      out.push({ x: i * 20, y: j * 20, fill: `rgb(${r},${g},${b})`, o: 0.35 + p * 0.6 });
    }
    return out;
  }, []);
  return (
    <div className="search-fig">
      <figure>
        <svg viewBox="0 0 120 120" role="img" aria-label={t('gapBlindText')}>
          <rect x="0" y="0" width="120" height="120" className="sf-ground" />
          <polyline points={spiral} className="sf-path" />
          <circle cx="88" cy="34" r="7" className="sf-thermal" />
        </svg>
        <figcaption><strong>{t('gapBlind')}</strong><span>{t('gapBlindText')}</span></figcaption>
      </figure>
      <figure>
        <svg viewBox="0 0 120 120" role="img" aria-label={t('gapMapText')}>
          <rect x="0" y="0" width="120" height="120" className="sf-ground" />
          {cells.map((c, k) => (
            <rect key={k} x={c.x} y={c.y} width="20" height="20" style={{ fill: c.fill, opacity: c.o }} />
          ))}
          <polyline points="12,108 60,70 88,34" className="sf-path direct" />
          <circle cx="88" cy="34" r="7" className="sf-thermal" />
        </svg>
        <figcaption><strong>{t('gapMap')}</strong><span>{t('gapMapText')}</span></figcaption>
      </figure>
    </div>
  );
}

/** 1 / (1 - f): arithmetic on a stated assumption, not a measurement. Flight
 * duration, never range — see the wording rules in strings.js. */
function GainCalculator({ t, num }) {
  const [base, setBase] = useState(4);
  const [share, setShare] = useState(Math.round(REF_AUTOSOAR * 100));
  const f = share / 100;
  const mult = 1 / (1 - f);
  const hours = base * mult;

  // Chart geometry: f on x (0..F_MAX), multiplier on y (1..5).
  const W = 320, H = 200, P = { l: 34, r: 10, t: 12, b: 28 };
  const x = v => P.l + (v / F_MAX) * (W - P.l - P.r);
  const y = m => H - P.b - ((Math.min(m, 5) - 1) / 4) * (H - P.t - P.b);
  const curve = useMemo(() => {
    const pts = [];
    for (let v = 0; v <= F_MAX + 1e-9; v += 0.01) pts.push(`${x(v).toFixed(1)},${y(1 / (1 - v)).toFixed(1)}`);
    return pts.join(' ');
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  return (
    <div className="gain">
      <div className="gain-controls">
        <label className="gain-field">
          <span className="gain-label">{t('gainBase')}</span>
          <span className="gain-value">{t('gainHours', { h: num(base, 0) })}</span>
          <input type="range" min="1" max="12" step="1" value={base}
                 onChange={e => setBase(Number(e.target.value))} />
        </label>
        <label className="gain-field">
          <span className="gain-label">{t('gainShare')}</span>
          <span className="gain-value">{t('pct', { n: share })}</span>
          <input type="range" min="0" max={F_MAX * 100} step="1" value={share}
                 onChange={e => setShare(Number(e.target.value))} />
        </label>
        <ul className="gain-refs">
          <li><button type="button" onClick={() => setShare(Math.round(REF_AUTOSOAR * 100))}>
            {t('gainRefAuto')} · {t('pct', { n: Math.round(REF_AUTOSOAR * 100) })}</button></li>
          <li><button type="button" onClick={() => setShare(Math.round(REF_NASA * 100))}>
            {t('gainRefNasa')} · {t('pct', { n: Math.round(REF_NASA * 100) })}</button></li>
        </ul>
        <p className="meta">{t('gainAssume')}</p>
      </div>

      <div className="gain-result" aria-live="polite">
        <p className="gain-label">{t('gainResult')}</p>
        <p className="gain-big">{t('gainHours', { h: num(hours, 1) })}</p>
        <p className="gain-sub">
          <span>{t('gainTimes', { x: num(mult, 2) })}</span>
          <span className="lift">{t('gainPct', { n: Math.round((mult - 1) * 100) })}</span>
          <span className="lift">{t('gainExtra', { h: num(hours - base, 1) })}</span>
        </p>
        <svg className="gain-chart" viewBox={`0 0 ${W} ${H}`} role="img" aria-label={t('gainChartAlt')}>
          {[1, 2, 3, 4, 5].map(m => (
            <g key={m}>
              <line x1={P.l} x2={W - P.r} y1={y(m)} y2={y(m)} className="gc-grid" />
              <text x={P.l - 6} y={y(m) + 4} className="gc-tick" textAnchor="end">{m}×</text>
            </g>
          ))}
          {[0, 0.2, 0.4, 0.6, 0.8].map(v => (
            <text key={v} x={x(v)} y={H - 10} className="gc-tick" textAnchor="middle">{t('pct', { n: Math.round(v * 100) })}</text>
          ))}
          <polyline points={curve} className="gc-curve" />
          <line x1={x(f)} x2={x(f)} y1={y(1)} y2={y(mult)} className="gc-drop" />
          <circle cx={x(f)} cy={y(mult)} r="5" className="gc-dot" />
        </svg>
      </div>
    </div>
  );
}
