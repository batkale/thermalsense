// Copy for the landing page (/about). The page is a short pitch that scrolls
// as one page, then an appendix of evidence that opens on request. Same
// contract as i18n/strings.js: Turkish is the default, every key exists in
// both languages. A separate dictionary so the map app's bundle does not carry
// a page of prose. A value may be an array: those are list items, rendered in
// order.
//
// Rules from the second İsmet Bey meeting and Tolga's review (1 Dec 2026) —
// they come first, and bind every edit:
//   - We make software, not aircraft. The market is aviation (flight-planning)
//     software, sized as such; never a platform market (the old TAM was the
//     fixed-wing UAV market, and it confused the reader).
//   - Lead with where thermals are used today: paragliding and gliding. They
//     are the first users and the test ground ("there is no product to flight
//     test yet"). Low-altitude fixed-wing UAVs are the next step.
//   - Civil first; public safety is the dual-use extension. Do not pitch
//     longer military patrols ("I would send the 20-hour aircraft instead").
//     The value is the time not lost searching, not 10 h becoming 11 h.
//   - Segments are personas under paraglider / glider / UAV, and use cases
//     split civil vs public safety, naming who uses it.
//   - Every organisation named is someone we want to talk to. Never imply a
//     partnership or an endorsement; the page says there is no agreement yet.
//   - Competitors one per column, never grouped.
//   - How we make money is a hypothesis until customer interviews; the canvas
//     says so, and no revenue figure is written before them.
//   - Show the 20%: the pitch stays short; measurements go to the appendix.
//   - Plain, natural Turkish: short sentences, active voice, no calques.
//   - Minimal and bold (founder's call, same day): headlines are one-line
//     claims, body copy one or two sentences. The cover's "Termallerle iki
//     kat uzun uçun" is a claim about thermals, inside the published range
//     1.6× (AutoSOAR, 3 of 7.8 h climbing, through 1 / (1 − f)) to 4.3×
//     (NASA simulation). `coverNote` says so, and that the map's own share is
//     unmeasured; it stays next to the headline. Never write that
//     ThermalSense itself doubles flight time before the field trial
//     measures it.
//
// Rules from the TUSAŞ HANGAR BİGG mentor review (Nov 2026), still binding:
//   - Never "İHA"/"UAV" on its own: "alçak irtifa sabit kanatlı İHA" /
//     "low-altitude fixed-wing UAV", or at least "sabit kanatlı İHA" (a bare
//     İHA reads as a quadcopter, which cannot soar). No "long/high endurance"
//     class names.
//   - The data is "termal verisi / telemetrisi", not "planör verisi". Say once
//     where it comes from (OGN), then call it what it is.
//   - The claim is flight duration (havada kalış / uçuş süresi), never range.
//   - The aircraft flies its planned mission; a thermal is used inside the
//     mission area or planned corridor, never as a reason to divert.
//   - The aircraft has no internet in flight and carries no extra hardware.
//     Maps are computed before flight and handed to the ground control station.
//
// Three kinds of figure appear here and they must never be confused:
//
//   1. Third-party results, each with its source on the page (REFS in
//      Landing.jsx is the bibliography):
//      - NASA Dryden flight tests (2005 press release): 17 flights, +60 min
//        endurance, 23 updrafts averaging 172 m, best 844 m.
//      - Allen (2005), NTRS 20050041655: simulation, 2 h -> 8.6 h yearly
//        average, 14 h summer, 8 h winter maximum.
//      - Depenbusch, Bird & Langelaan (2018), J. Field Robotics 35(4): 7.8 h
//        with soaring engaged, ~3 h climbing in thermals.
//      - Market, read 1 Dec 2026: Intel Market Research, UAV software market
//        (IMR-63786, published 17 Aug 2026): USD 4.1515 B in 2025, USD 8.3030
//        B by 2034, ~8% CAGR. 360iResearch, drone flight planning software
//        market (published 13 Jan 2026): USD 472.21 M in 2025, USD 740.12 M
//        by 2032, 6.63% CAGR. Report definitions differ widely; quote them as
//        orders of magnitude.
//      - Babadağ: Sözcü, 17 Nov 2023, quoting Babadağ Teleferik's general
//        manager: 224,000 flights by the end of October 2023 (198,000 in all
//        of 2022, then the record). TRT Haber, 7 Sep 2022: 167,000 in 2021.
//      - Prices: SkySight USD 89/yr (Cumulus Soaring store), TopMeteo EUR
//        67.90–139.90/yr (topmeteo.eu). Checked 17 Nov 2026.
//      - Competitor cells: what each product's own pages and publications
//        show. A cell we could not verify is "—", never a guess.
//      - The chronology (appendix, `tl*` keys): every figure in it is the
//        cited publication's own, read from its abstract or page on 20 Nov
//        2026 — e.g. Hernández-Aguayo et al. (arXiv:2608.00241) 123.6 m/°C
//        for warm-season midday low mountains, not for all of France; SOARNET's
//        0.98 F1 is on its training/validation sets. Sources are TIMELINE in
//        Landing.jsx. The `fr*` frontier lines summarise those rows and claim
//        only what was not found in that search, never that nobody does it.
//   2. ThermalSense's own measurements: the offline score is copied from
//      CLAUDE.md (16 Nov 2026, `--variant base --by-hour`; Landing.jsx SCORES);
//      the horizon table is /verification/summary?days=30 on the live node,
//      read 19 Nov 2026 (Landing.jsx HORIZONS), and the cover's 0.69–0.72 is
//      its pooled AUC from 15 min to 2 h; the full-resolution terrain gain
//      (msTerrainText) is the 17 Nov paired delta on the 6 Nov buffer, +0.023
//      to +0.027 over three fold seeds (CLAUDE.md). Re-measure there, change
//      here.
//   3. Assumptions, labelled as such on the page: the 1 / (1 − f) calculator,
//      the TRL levels (our own assessment) and the business model canvas.
//
// No figure on this page says how much ThermalSense itself extends flight
// duration — that has not been measured, and the page says so.

import { DEFAULT_LANG } from '../i18n/strings.js';

const STRINGS = {
  tr: {
    docTitle:     'ThermalSense · Termallerle iki kat uzun uçun',
    skipToContent:'İçeriğe geç',
    navLabel:     'Sunum bölümleri',
    navTeam:      'Ekip',
    navSolution:  'Nasıl çalışır',
    navProduct:   'Ürün',
    navUses:      'Kullanım alanları',
    navMarket:    'Pazar',
    navCompete:   'Rakipler',
    navModel:     'İş modeli',
    navContact:   'İletişim',
    navHorizon:   'Tahmin ufku',
    openMap:      'Canlı haritayı aç',
    openMapShort: 'Canlı harita',
    openCompare:  'Ham veri ↔ AI karşılaştırmasını aç',
    technical:    'Eğitim panelini aç',
    pct:          '%{n}',

    // 01 cover
    eyebrow:      'Havacılık yazılımı · Yapay zekâ · Sivil ve çift kullanım',
    coverA:       'Bedava enerji havada.',
    coverB:       'Termallerle iki kat uzun uçun.',
    coverLede:    'ThermalSense termalleri kalkıştan önce, 50 metre çözünürlükle '
                + 'haritalar.',
    coverCta:     '5 dakikalık görüşünüzü verin',
    proof1Fig:    '4,3×',
    proof1:       'NASA simülasyonunda termalle havada kalış.',
    proof2Fig:    '50 m',
    proof2:       'harita çözünürlüğü; hava modelleri kilometreyle çalışır.',
    proof3Fig:    '2 sa',
    proof3:       'önceden, gerçek uçuşlarla doğrulanmış tahmin.',
    coverNote:    'İki kat: yayımlanmış sonuçlar 1,6×–4,3×. Haritanın kendi '
                + 'katkısı saha denemesinde ölçülecek.',
    coverStatus:  'Canlı: her beş dakikada yeniden öğreniyor.',
    // hero simulation (ThermalField)
    simAlt:        'Canlandırma: karanlık bir harita ızgarası üzerinde düz '
                 + 'uçan ve daire çizen hava araçları; daire çizilen yerlerde '
                 + 'hücreler ısınıyor',
    simCaption:    'Canlandırma, canlı veri değil. Göremediği bir termale giren '
                 + 'süzülen hava aracı daire çizmeye başlar ve altındaki '
                 + 'hücreler onun bıraktığı termal verisiyle ısınır. Model de '
                 + 'tam olarak böyle öğrenir.',
    simReveal:     'Gizli termalleri göster',
    simHide:       'Termalleri gizle',
    simPause:      'Durdur',
    simPlay:       'Oynat',
    simCircling:   'daire çiziyor',
    simCruising:   'düz uçuş',
    simScale:      'termal olasılığı',
    low:           'düşük',
    high:          'yüksek',

    // live strip
    liveNow:       'ThermalSense şu anda dünya genelinde {n} aktif termali '
                 + 'izliyor.',
    // 02 team
    teamTitle:    'İki kurucu, sıfırdan canlıya.',
    teamIntro:    'Veri hattı, model, doğrulama defteri ve harita: hepsini biz '
                + 'yazdık, biz işletiyoruz.',
    roleCofounder:'Kurucu ortak',

    // 03 milestones
    msTitle:      'Fikir değil, çalışan sistem.',
    roadDone:     'tamamlandı',
    msLiveWhen:   'Ağustos 2026',
    msLive:       'Canlı sistem',
    msLiveText:   'Model, etiketlerini açık uçuş verisinden kendisi topluyor ve '
                + 'kendini yeniden eğitiyor.',
    msLedgerWhen: 'Kasım 2026',
    msLedger:     'Doğrulama defteri',
    msLedgerText: 'Her tahmin önceden kaydediliyor, sonra gerçek uçuşlarla '
                + 'puanlanıyor.',
    msTerrainWhen:'Kasım 2026',
    msTerrain:    '30 m arazi ve 3B görünüm',
    msTerrainText: '30 m arazi modele girdi: harita içi sıralama +0,02–0,03 AUC.',
    msTurkeyWhen: '2027 · 1. çeyrek',
    msTurkey:     'Türkiye verisi',
    msTurkeyText: 'Babadağ ve İnönü’de OGN alıcısı, Türk uçuş kayıtları için veri '
                + 'anlaşmaları.',
    msFieldWhen:  '2027 · 2.–3. çeyrek',
    msField:      'Pilotlarla saha denemesi',
    msFieldText:  'Babadağ’da yamaç paraşütü, İnönü’de planör pilotlarıyla gerçek '
                + 'kullanım.',
    msUavWhen:    '2027 · 4. çeyrek – 2028',
    msUav:        'İHA entegrasyonu ve uçuş testi',
    msUavText:    'Harita YKİ görev dosyalarına; platform ortağıyla haritalı ve '
                + 'haritasız eşleştirilmiş uçuşlar.',
    trlNow:       'TRL {n} · bugün',
    trlTarget:    'TRL {n} hedefi',
    msMeta:       'TRL bizim öz değerlendirmemizdir. 5: gerçek ortamda '
                + 'doğrulandı. 6: kullanıcıyla sahada gösterildi. 7: operasyonel '
                + 'ortamda gösterildi.',
    gapBlind:     'Kör arama',
    gapBlindText: 'Termale rastlayana kadar spiral.',
    gapMap:       'Önsel harita',
    gapMapText:   'Arama en olası hücreden başlar.',
    // 05 solution
    solTitle:     'Termali aramayın. Kalkmadan bilin.',
    solIntro:     'Termal görünmez; pilot da sabit kanatlı İHA da onu ancak '
                + 'içine girince bulur ve aramaya giden her dakika irtifa ya da '
                + 'batarya demektir. ThermalSense onu kalkıştan önce gösterir: '
                + 'yalnızca yazılım, araca donanım takılmaz, uçuşta internet '
                + 'gerekmez.',
    sol1:         'Açık veri',
    sol1Text:     'Hava tahmini, 30 m arazi modeli ve güneşin konumu.',
    sol2:         'Öğrenen model',
    sol2Text:     'Daire çizip tırmanan her hava aracı bir örnek. Model her 5 '
                + 'dakikada yeniden öğrenir.',
    sol3:         'Uçuştan önce harita',
    sol3Text:     'Kalkıştan önce pilotun ekranına ya da Yer Kontrol İstasyonu’na '
                + '(YKİ).',
    evTitle:      'Kanıtlı: termal, uçuş süresini katlar.',
    evIntro:      'Yayımlanmış çalışmalardan; ThermalSense ile elde edilmedi.',
    ev1Fig:       '+60 dk',
    ev1Who:       'NASA Dryden · uçuş testi',
    ev1Text:      'Küçük sabit kanatlı İHA, 17 uçuşta termallerle havada kalışına '
                + '60 dakika ekledi.',
    ev2Fig:       '2 → 8,6 sa',
    ev2Who:       'NASA, Allen (2005) · simülasyon',
    ev2Text:      '2 saatlik sabit kanatlı İHA, termallerle yıllık ortalamada 8,6 '
                + 'saat uçtu.',
    ev3Fig:       '7,8 sa',
    ev3Who:       'Penn State AutoSOAR · uçuş testi',
    ev3Text:      '7,8 saatlik uçuşun yaklaşık 3 saati termalde tırmanarak geçti.',
    evSource:     'Kaynak',

    // 06 product
    prodTitle:    'Slaytta değil, canlıda.',
    prodIntro:    'Uçacağınız yeri ve saati seçin; termalin en olası olduğu '
                + 'yerler haritada yanar.',
    fact1Fig:     '1 tık',
    fact1Unit:    'harita',
    fact1Text:    'Bir noktaya tıklayın; termal haritası saniyeler içinde gelir.',
    fact2Fig:     '0',
    fact2Unit:    'ek donanım',
    fact2Text:    'Araca hiçbir şey takılmaz; tarayıcı ya da YKİ yeter.',
    fact3Fig:     '5 dk',
    fact3Unit:    'yeniden öğrenme',
    fact3Text:    'Her beş dakikada gerçek uçuşlardan yeniden öğrenir.',
    scoreTitle:   'Ölçülen sonuç',
    scoreText:    'Ölçüt: aynı gün, aynı bölge ve aynı saat içinde, tırmanış '
                + 'olan noktayı olmayandan doğru sıralama olasılığı. 0,50 '
                + 'yazı-turadır.',
    rowModel:     'ThermalSense modeli',
    rowSun:       'Yalnızca güneş açısı',
    rowTerrain:   'Yalnızca arazi',
    rowAlps:      'ThermalSense · Alpler',
    rowIberia:    'ThermalSense · İberya',
    scoreHonest:  'Model tek başına her girdiden iyi sıralıyor; en çok veri olan '
                + 'bölgelerde 0,61’e çıkıyor. Türkiye’yi ölçecek veri henüz yok.',
    scoreMeta:    'Mikro AUC, 16 Kasım 2026. 47.419 örnek, %95 bootstrap güven '
                + 'aralığı: model 0,539–0,601; arazi 0,493–0,557.',
    demoTitle:    'Ham veri ↔ ThermalSense AI',
    demoText:     'Solda hava servisinin tek değeri, sağda aynı veriden 50 '
                + 'metrelik termal haritası.',
    // 07 use cases
    usesTitle:    'Termalle uçan herkes için.',
    usesIntro:    'Önce pilotlar, sonra alçak irtifa sabit kanatlı İHA’lar.',
    perWho:       'Kim',
    perNeed:      'İhtiyacı',
    perGets:      'ThermalSense ne verir',
    per1:         'Yamaç paraşütü',
    per1Who:      'Kros pilotları, okullar, tandem işletmeleri',
    per1Need:     'Hangi yamaç, hangi saat? Güne başlamadan karar vermek.',
    per1Gets:     'Saat saat termal haritası ve termal tavanı, kalkış öncesi '
                + 'brifing için.',
    per2:         'Planör',
    per2Who:      'Planör kulüpleri, eğitmenler, kros pilotları',
    per2Need:     'Günün rotasını kurmak ve ilk termali bulmak.',
    per2Gets:     'Rota boyunca termalin en olası olduğu hücreler; kulübün '
                + 'günlük brifingi için tek ekran.',
    per3:         'Alçak irtifa sabit kanatlı İHA',
    per3Who:      'Sivil ve kamu İHA operatörleri, platform üreticileri',
    per3Need:     'Görev bölgesi üzerinde aynı bataryayla daha uzun kalmak.',
    per3Gets:     'Görev bölgesi içinde olasılığı yüksek bekleme noktaları, '
                + 'uçuştan önce YKİ’ye yüklenir. Araç rotasından sapmaz.',
    per3Note:     'Yaklaşık 3.000 m altında uçan sabit kanatlı İHA; döner '
                + 'kanatlılar termal kullanamaz.',
    segCivil:     'Sivil kullanım',
    // [who, what]: who uses it, then what for.
    segCivilItems: [
      ['Kulüpler ve okullar', 'Yamaç paraşütü ve planör: günlük uçuş brifingi.'],
      ['Orman Genel Müdürlüğü', 'Yangın gözetimi. Yangın riskinin en yüksek '
        + 'olduğu sıcak, kuru günler, termallerin de en güçlü olduğu günlerdir.'],
      ['AFAD', 'Afet sonrası hasar tespiti. Geniş alanı tarayan sabit kanatlı '
        + 'İHA, bölge üzerinde daha uzun kalır.'],
      ['Enerji, altyapı, tarım', 'Harita, enerji hattı, boru hattı ve tarla '
        + 'denetimi: uzun koridor görevleri.'],
    ],
    segPublic:    'Kamu güvenliği · çift kullanım',
    segPublicItems: [
      ['Sahil Güvenlik', 'Kıyı gözetimi.'],
      ['Jandarma, Emniyet', 'Kırsal alanda arama kurtarma ve gözetim.'],
    ],
    segNote:      'Önce sivil kullanım. Kurum adları örnektir; henüz anlaşma yok.',
    // 08 market
    mktTitle:     '4,15 milyar dolarlık pazara termal katmanı.',
    mktIntro:     'Uçak satmıyoruz; uçuş planlamasına eklenen yazılım satıyoruz.',
    tamLabel:     'Geniş pazar · TAM',
    tamFig:       '4,15 Mr $',
    tamWhat:      'Küresel İHA yazılımı pazarı, 2025',
    tamText:      'Yılda ~%8 büyüme; 2034’te 8,30 Mr $.',
    samLabel:     'Doğrudan pazar · SAM',
    samFig:       '472 M $',
    samWhat:      'İHA uçuş planlama yazılımı, 2025',
    samText:      'Yılda %6,63 büyüme; 2032’de 740 M $. Bizim katmanımız.',
    somLabel:     'İlk adım · SOM',
    somFig:       'Türkiye',
    somWhat:      'Pilotlar, kulüpler, ilk kamu pilot projesi',
    somText:      'Babadağ’dan 2023’te ekim sonuna kadar 224 bin yamaç paraşütü '
                + 'uçuşu. Gelir rakamı müşteri görüşmelerinden sonra.',
    mktPlayers:   'Fiyat çıpası: pilotlara süzülme tahmini yılda 70–150 $/€ '
                + '(SkySight 89 $; TopMeteo 67,90–139,90 €).',
    mktMeta:      'Kaynaklar: Intel Market Research (Ağustos 2026), 360iResearch '
                + '(Ocak 2026), Sözcü (Kasım 2023). Rapor tanımları farklıdır; '
                + 'rakamlar büyüklüğü gösterir.',
    // 09 competition
    cmpTitle:     'Bu saat, 50 metre. Rakiplerde yok.',
    cmpIntro:     'Her rakip ayrı sütunda. Doğrulayamadığımız hücreler “—”.',
    cmpColUs:     'ThermalSense',
    cmpColSkysight:'SkySight',
    cmpColTopmeteo:'TopMeteo',
    cmpColWindy:  'Windy',
    cmpColWeglide:'WeGlide sıcak noktaları',
    cmpColKk7:    'thermal.kk7.ch',
    cmpColArdusoar:'ArduSoar',
    cmpRowWhat:   'Ne verir',
    cmpRowToday:  'Bugün, bu saat için mi?',
    cmpRowRes:    'Mekânsal çözünürlük',
    cmpRowLearn:  'Gözlenen tırmanışlardan öğrenme',
    cmpRowAudit:  'Kamuya açık doğrulama',
    cmpRowUser:   'Hedef kullanıcı',
    cmpRowPrice:  'Fiyat',
    cmpYes:       'Evet',
    cmpDash:      '—',
    cmpWhatUs:    'Belirli bir saat için termal olasılığı',
    cmpWhatSoar:  'Süzülme hava tahmini',
    cmpWhatNwp:   'Genel hava tahmini',
    cmpWhatHotspot:'Termal sıcak nokta haritaları',
    cmpWhatKk7:   'Uçuş kayıtlarından termal haritası',
    cmpWhatOnboard:'Uçuş sırasında termal tespiti',
    cmpTodayClim: 'Hayır: iklimsel ortalama',
    cmpTodayOnboard:'Yalnızca uçarken',
    cmpResUs:     '50 m hücre',
    cmpResNwp:    'Km ölçekli model ızgarası',
    cmpResOnboard:'Yalnızca aracın bulunduğu nokta',
    cmpLearnUs:   'Var, her 5 dakikada',
    cmpLearnNone: 'Yayımlanmış bir döngü bulunamadı',
    cmpLearnHotspot:'Var, yüklenen uçuşlardan',
    cmpLearnKk7:  'Var, IGC kayıtlarından',
    cmpLearnOnboard:'Uçuş içinde, kalıcı değil',
    cmpAuditUs:   'Değiştirilemez defter, ufuk bazında skor',
    cmpAuditNone: 'Bulunamadı',
    cmpUserUs:    'Pilot, kulüp, İHA operatörü',
    cmpUserSoar:  'Planör ve yamaç paraşütü pilotu',
    cmpUserNwp:   'Genel kullanıcı',
    cmpUserPilot: 'Süzülen hava aracı pilotu',
    cmpUserOnboard:'Otopilot',
    cmpPriceUs:   'Müşteri görüşmeleriyle belirlenecek',
    cmpPriceSkysight:'89 $/yıl',
    cmpPriceTopmeteo:'67,90–139,90 €/yıl',
    cmpPriceNwp:  'Ücretsiz / abonelik',
    cmpPriceKk7:  'Ücretsiz (CC BY-NC-SA)',
    cmpPriceOnboard:'Açık kaynak',
    cmpNote:      'ArduSoar tamamlayıcıdır: termali uçarken bulur, harita ona '
                + 'nereye bakacağını söyler. Fiyatlar satıcı sayfalarından, Kasım '
                + '2026.',
    advTitle:     'Farkımız',
    adv1:         'Kendiliğinden büyüyen veri',
    adv1Text:     'Her gün milyonlarca açık uçuş kaydıyla büyür. Rakibin filo '
                + 'uçurması gerekir.',
    adv2:         'Kendini denetleyen tahmin',
    adv2Text:     'Her tahmin önceden kaydedilir, sonra gerçek uçuşlarla '
                + 'puanlanır.',
    adv3:         'Yalnızca yazılım',
    adv3Text:     'Donanım yok, uçuşta internet yok. Tek bir sunucuda çalışır.',
    // 10 business model canvas
    bmcTitle:     'İş modeli kanvası',
    bmcIntro:     'Hipotez; her müşteri görüşmesiyle güncelleniyor.',
    bmcPartnersT: 'Kilit ortaklar',
    bmcPartners: [
      'Open Glider Network: açık termal telemetrisi',
      'Copernicus ve Open-Meteo: arazi ve hava verisi',
      'Yamaç paraşütü ve planör kulüpleri: test sahası, geri bildirim',
      'Platform ve YKİ üreticileri: entegrasyon',
    ],
    bmcActivitiesT: 'Kilit faaliyetler',
    bmcActivities: [
      'Modeli her 5 dakikada gerçek uçuşlarla yeniden eğitmek',
      'Tahminleri önceden kaydedip sonra puanlamak',
      'Uçuş planlama ve YKİ yazılımlarıyla entegrasyon',
    ],
    bmcResourcesT: 'Kilit kaynaklar',
    bmcResources: [
      'Kendi etiketini toplayan veri hattı ve uçuş arşivi',
      'Doğrulama defteri',
      '30 m arazi işleme ve model altyapısı',
    ],
    bmcValueT:    'Değer önerisi',
    bmcValue: [
      'Pilot: kalkmadan önce, bugün bu saatte termalin en olası olduğu yer',
      'İHA operatörü: ek donanım olmadan görev bölgesi üzerinde daha uzun kalış',
      'Kurum: önceden kaydedilen ve sonra puanlanan, denetlenebilir tahmin',
    ],
    bmcRelationsT:'Müşteri ilişkileri',
    bmcRelations: [
      'Kulüplerle ve pilotlarla doğrudan geri bildirim',
      'Kurumlarla ortak pilot proje',
    ],
    bmcChannelsT: 'Kanallar',
    bmcChannels: [
      'Web uygulaması (canlı harita)',
      'Kulüpler, okullar ve hava sporları federasyonu',
      'YKİ ve uçuş planlama yazılımlarına eklenti (planlanan)',
    ],
    bmcSegmentsT: 'Müşteri segmentleri',
    bmcSegments: [
      'Yamaç paraşütü pilotları, okulları ve tandem işletmeleri',
      'Planör kulüpleri ve pilotları',
      'Sivil kamu İHA operatörleri (orman, afet)',
      'Kamu güvenliği (çift kullanım)',
    ],
    bmcCostsT:    'Maliyet yapısı',
    bmcCosts: [
      'Ekip',
      'Bulut sunucu: bugün 2 çekirdekli tek bir sunucu',
      'Veri: bugün ücretsiz kaynaklar; ticari kullanımda hava verisi aboneliği '
        + 'gerekir',
      'Saha denemeleri ve uçuş testleri',
    ],
    bmcRevenueT:  'Gelir akışları · hipotez',
    bmcRevenue: [
      'Pilot aboneliği (bugünkü çıpa: yılda 70–150 $/€)',
      'Kulüp ve okul lisansı',
      'Kurumsal lisans ya da proje bazlı sözleşme',
      'Platform üreticisine entegrasyon lisansı',
    ],

    // 11 partners and contact
    contactTitle: '5 dakikanızı istiyoruz.',
    contactText:  'Pilot ya da mühendisseniz, eksik olanı söyleyin. Satış yok; '
                + 'kısa bir görüşme.',
    contactCta:   'E-postayla görüşme ayarlayın',
    contactSubject:'ThermalSense · 5 dakikalık görüş',
    contactInvest: 'Yatırımcılar için: ön tohum turu ve pilot proje ortağı '
                + 'arıyoruz.',
    partnersTitle:'Görüşmek istediğimiz kurumlar',
    pgField:      'Saha ve kullanıcılar',
    pgFieldItems: ['Babadağ ve Ölüdeniz yamaç paraşütü kulüpleri', 'THK İnönü (planör)'],
    pgCivil:      'Sivil kamu',
    pgCivilItems: ['Orman Genel Müdürlüğü', 'AFAD'],
    pgSecurity:   'Kamu güvenliği',
    pgSecurityItems: ['Sahil Güvenlik Komutanlığı', 'Jandarma Genel Komutanlığı'],
    pgIndustry:   'Sanayi: platform ve YKİ',
    pgIndustryItems: ['TUSAŞ', 'HAVELSAN', 'Baykar', 'STM'],
    partnersNote: 'Henüz anlaşma yok. Önce öğrenmek, sonra pilot proje.',
    // appendix
    appTitle:     'Ek: teknik kanıt',
    appIntro:     'Sunumun arkasındaki ölçümler. Her rakam güven aralığı ve '
                + 'kaynağıyla birlikte.',

    // appendix · horizon
    hzTitle:      'Kaç saat önceden, ne kadar doğru?',
    hzIntro:      'Her tahmin, zamanı gelmeden değiştirilemez bir deftere yazılır; '
                + 'zamanı gelince o bölgede gerçekten uçan hava araçlarıyla '
                + 'puanlanır. Tablo bu defterin son 30 gününden; hiçbir satır '
                + 'sonradan seçilmedi.',
    hzColHorizon: 'Ufuk',
    hzColPooled:  'Termal bölge ve saatini ayırt etme (AUC)',
    hzColHit:     'Tırmanışların sıcak noktaya düşme oranı (şans: %20)',
    hzColWithin:  'Harita içi sıralama (AUC)',
    hzColN:       'Trafikle puanlanan tahmin',
    hzMin:        '{n} dk',
    hzHour:       '{n} sa',
    hzPendingRow: 'Ölçülüyor',
    hzPending:    '6 saatlik ufuk 17 Kasım 2026’da deftere eklendi; 19 Kasım’da '
                + 'trafikle puanlanabilen yalnızca 8 tahmini vardı, okumak için '
                + 'çok az. Ölçmediğimiz bir ufuk için rakam yazmıyoruz.',
    hzReadTitle:  'Okuma',
    hzRead:       'Model, termalin hangi bölgede ve hangi saatte olacağını 2 saat '
                + 'önceden 0,69–0,72 AUC ile ayırt ediyor ve bu ayrım ufukla '
                + 'düşmüyor. 3 saatte 0,58’e iniyor: yazı-turanın hâlâ üzerinde, '
                + 'ama aralığı geniş. Harita içindeki sıcak noktaların isabeti 15 '
                + 've 30 dakikada şansın (%20) açıkça üzerinde; 1 saatten '
                + 'itibaren şans düzeyinde ya da hemen altında (%18–20) ve '
                + 'aralık şansı kapsıyor. Bugünkü dürüst iddiamız: uçuş öncesi '
                + 'planlamada 2 saat önceden “nerede ve ne zaman termal var” '
                + 'sorusuna güvenilir yanıt, hücre ölçeğinde konum için ise '
                + 'yarım saat. Hücre ölçeğindeki isabeti uzatmak, sıradaki teknik '
                + 'hedefimiz.',
    hzMeta:       'Doğrulama defteri, son 30 gün, 19 Kasım 2026. Köşeli '
                + 'parantezler %95 bootstrap güven aralığıdır. Sıcak nokta: '
                + 'haritanın en yüksek olasılıklı %20’lik hücreleri. AUC 0,50 '
                + 'yazı-turadır. Tahminlerin çoğu, puanlanacak trafik olmadığı '
                + 'için “doğrulanamaz” sayılır ve hesaba katılmaz.',

    // appendix · gain
    gainTitle:    'Uçuş süresi ne kadar uzar?',
    gainIntro:    'Hesap basit: motor kapalı geçen süre bataryadan düşmez. '
                + 'Uçuşun f kadarı motorsuz geçerse, aynı batarya ile havada '
                + 'kalış süresi yaklaşık 1 / (1 − f) katına çıkar. Menzil değil, '
                + 'görev bölgesi üzerindeki süre uzar.',
    gainBase:     'Nominal havada kalış',
    gainShare:    'Motorsuz geçen pay (f)',
    gainResult:   'Termallerle',
    gainTimes:    '{x} kat',
    gainHours:    '{h} sa',
    gainExtra:    '+{h} sa havada kalış',
    gainPct:      'uçuş süresi +%{n}',
    gainRefAuto:  'AutoSOAR: termalde tırmanış payı',
    gainRefNasa:  'NASA simülasyonu: yıllık ortalama',
    gainChartAlt: 'Motorsuz geçen paya göre havada kalış çarpanı eğrisi',
    gainAssume:   'Varsayım: aviyonik ve faydalı yükün tüketimi ihmal edildi; '
                + 'bunlar eklenince çarpan düşer.',
    gainHonestTitle: 'Bu bir hesap, ölçüm değil.',
    gainHonest:   'ThermalSense’in f’yi ne kadar artırdığını henüz ölçmedik. '
                + 'Hipotezimiz şu: önsel harita aramaya giden süreyi kısaltır ve '
                + 'kısalan her dakika f’ye eklenir. Bunu ölçmek, saha denemesi ve '
                + 'uçuş testi kilometre taşlarının işi. Üç yayını tek bir '
                + 'ortalamaya indirmedik: biri uçuş testinde eklenen dakikayı, '
                + 'biri yıllık simülasyonu, biri motorsuz geçen payı ölçüyor.',

    // appendix · chronology
    tlTitle:      'Termal tahmini bugüne nasıl geldi?',
    tlIntro:      'Termalin yerini bilmek için dört yol denendi: fiziğini '
                + 'hesaplamak, hava tahminini yapay zekâyla yapmak, aracın '
                + 'termali uçarken kendisinin bulması ve gözlenen uçuşlardan '
                + 'harita çıkarmak. Aşağıda her adım yayınıyla birlikte, yayın '
                + 'yılına göre sıralı. Son satır dışındaki hiçbir sonuç '
                + 'ThermalSense ile elde edilmedi.',
    tlTrackPhysics: 'Fizik ve simülasyon',
    tlTrackOnboard: 'Uçuşta bulma',
    tlTrackData:  'Uçuş verisinden harita',
    tlTrackWeather: 'Yapay zekâ ile hava tahmini',
    tlTrackUs:    'ThermalSense',
    tlLenschowT:  'Termal ölçülmeye başlanıyor',
    tlLenschow:   'Araştırma uçağı ölçümleriyle, konvektif sınır tabakasındaki '
                + 'termallerin yapısı ve bu katmandaki taşınımdaki rolü '
                + 'incelendi. Sonraki termal modellerinin fiziksel zemini.',
    tlWharingtonT:'Pekiştirmeli öğrenme süzülmeye giriyor',
    tlWharington: 'Melbourne’de (RMIT) bir çalışma, süzülen bir hava aracının '
                + 'termali merkezlemesini pekiştirmeli öğrenmeyle denedi. '
                + 'Yalnızca simülasyonda.',
    tlNasaT:      'Sahada kanıt: +60 dakika',
    tlNasa:       'NASA Dryden’de küçük sabit kanatlı bir İHA, 17 uçuşta '
                + 'termalleri otonom kullanarak havada kalış süresine 60 dakika '
                + 'ekledi. Termali, içine girdiğinde ölçerek buluyordu.',
    tlRl2016T:    'Türbülanslı termalde öğrenen süzülme',
    tlRl2016:     'Konvektif türbülans simülasyonunda eğitilen pekiştirmeli '
                + 'öğrenme ajanları termalde tırmanmayı öğrendi ve süzülmeyi '
                + 'yönlendirmeye yeten algılayıcı ipuçlarını belirledi.',
    tlRl2018T:    'Öğrenilen politika gerçek planörde',
    tlRl2018:     '2 m kanat açıklıklı bir planör, sahada birkaç günlük kendi '
                + 'uçuş deneyiminden termalde tırmanmayı öğrendi. Kullandığı '
                + 'ipuçları: dikey rüzgâr ivmesi ve yatış eksenindeki tork.',
    tlAutopilotT: 'Otonom süzülme açık kaynak otopilotta',
    tlAutopilot:  'ArduSoar, termal tespitini yaygın bir açık kaynak otopilota '
                + 'taşıdı. Microsoft Research’ün POMDP tabanlı denetleyicisi, '
                + 'aynı anda termal kullanan iki küçük sabit kanatlı İHA ile '
                + 'uçuş testinden geçti. Penn State AutoSOAR, 7,8 saatlik '
                + 'uçuşun yaklaşık 3 saatini termalde tırmanarak geçirdi. Üçü '
                + 'de termali uçarken buluyor.',
    tlStorksT:    'Kuş izlerinden Avrupa yükselme haritası',
    tlStorks:     'Ak leylek GPS izleri ve yalnızca durağan arazi özellikleriyle '
                + '(topoğrafya, arazi örtüsü) eğitilen rastgele orman '
                + 'modelleri, Avrupa ölçeğinde yükselen hava olasılığı haritası '
                + 'çıkardı. Hava verisi kullanılmadı; belirli bir gün için '
                + 'tahmin değil.',
    tlSoarnetT:   'Pilot kayıtlarından sinir ağı',
    tlSoarnet:    'Bir yüksek lisans tezi, pilotların yayımladığı uçuş '
                + 'kayıtlarındaki termalleri etiket, hava ve araziyi girdi '
                + 'yaparak bir sinir ağı eğitti. Bildirilen 0,98 F1 skoru '
                + 'eğitim ve doğrulama kümesine ait; bağımsız bir test sonucu '
                + 'verilmiyor.',
    tlXcT:        'İlerlemek mi, tırmanmak mı?',
    tlXc:         'Stuttgart Üniversitesi’nin hiyerarşik pekiştirmeli öğrenme '
                + 'politikası, kros uçuşta mesafe almak ile termalde tırmanmak '
                + 'arasında karar veriyor. Simülasyonda eğitildi, otonom bir '
                + 'planörün gömülü donanımında uçuş testinden geçti.',
    tlGraphcastT: 'Yapay zekâ küresel hava tahmininde',
    tlGraphcast:  'GraphCast 10 günlük küresel tahmini bir dakikadan kısa sürede '
                + 'üretti ve ECMWF’nin deterministik modelini 1.380 doğrulama '
                + 'hedefinin %90’ında geçti. Izgarası 0,25° (yaklaşık 28 km); '
                + 'bir termal birkaç yüz metredir.',
    tlDayclassT:  'Gün düzeyinde: bugün termal olur mu?',
    tlDayclass:   'İngiltere’deki planör kulüplerinin on yıllık uçuşlarıyla '
                + 'eğitilen rastgele orman, bir günde en az bir uçuşun termalde '
                + 'süzülüp süzülmeyeceğini %81,2 doğrulukla tahmin etti. Cevap '
                + 'gün için; “nerede” sorusu yok.',
    tlHotspotsT:  'Kalabalık kaynaklı termal klimatolojisi',
    tlHotspots:   'WeGlide, kullanıcılarının yüklediği on milyonu aşkın '
                + 'termalden Orta Avrupa için 25 sıcak nokta haritası çıkardı: '
                + 'beş zaman dilimi × beş rüzgâr yönü. thermal.kk7.ch de '
                + 'haritalarını IGC uçuş kayıtlarından üretir. İkisi de '
                + '“genelde nerede” der, “bugün bu saatte nerede” demez.',
    tlVultureT:   'Rüzgârda sürüklenen termal, akbabadan ilhamla',
    tlVulture:    'Derin pekiştirmeli öğrenme, 0–6 m/s yatay rüzgârda '
                + 'sürüklenen bir termalde tırmanmayı öğrendi; öğrenilen '
                + 'davranış akbabalarınkiyle karşılaştırıldı. Basitleştirilmiş '
                + 'simülasyonda, uçuş testi yok.',
    tlStormcastT: 'Yapay zekâ kilometre ölçeğine iniyor',
    tlStormcast:  'NVIDIA’nın StormCast’i, NOAA’nın 3 km’lik konveksiyona izin '
                + 'veren modelini (HRRR) bir difüzyon modeliyle taklit ediyor: '
                + 'saatlik adım, sınır tabakasında sık dikey çözünürlük. '
                + 'Konvektif bulut kümeleri görünür hâle geliyor; tek tek '
                + 'termaller hâlâ ızgara aralığının altında.',
    tlAifsT:      'Yapay zekâ hava modeli operasyonda',
    tlAifs:       'ECMWF, yapay zekâ tahmin sistemi AIFS’i 25 Şubat 2025’te '
                + 'fizik tabanlı modelinin yanında operasyona aldı; topluluk '
                + '(ensemble) sürümü 1 Temmuz 2025’te izledi. Izgara aralığı '
                + '28 km.',
    tlLesT:       'Termalleri çözen simülasyon GPU’da',
    tlLes:        'Termalleri tek tek çözebilen Hollanda büyük girdap '
                + 'simülasyonu (LES) modeli DALES, A100 ve H100 GPU’lara '
                + 'taşındı. Termali fizikten hesaplamak hızlanıyor; ama her '
                + 'saha ve her gün için ayrı ve pahalı bir koşu olarak kalıyor.',
    tlParaglidersT: 'Yamaç paraşütçüleri konveksiyon algılayıcısı',
    tlParagliders:'Fransa’da 2017–2024 arasındaki 110.730 yamaç paraşütü '
                + 'uçuşundan 1,47 milyon tırmanış ayrıştırıldı. Sıcak mevsimde, '
                + 'öğle saatlerinde ve alçak dağlarda termal tavanı, sıcaklık '
                + 'ile çiy noktası farkının 123,6 m/°C katı çıktı: kuramsal '
                + 'yoğuşma seviyesine (125 m/°C) %1 yakın. Makine öğrenmesi ve '
                + 'tahmin skoru yok; amaç belirleyicileri bulmak.',
    tlUsT:        'Gözlenen tırmanışlardan sürekli öğrenen, kendini puanlayan '
                + 'harita',
    tlUs:         'Belirli bir saat için 50 m hücrede termal olasılığı veren, '
                + 'dünya genelindeki termal telemetrisinden her beş dakikada '
                + 'yeniden eğitilen ve her tahmini zamanından önce deftere '
                + 'yazıp sonra gerçek uçuşlarla puanlayan model. Skoru ve '
                + 'doğrulanmış ufku yukarıda, güven aralıklarıyla.',
    frTitle:      'Bugün sınır nerede?',
    fr1:          'Hava modelleri termal gününü görür',
    fr1Text:      'Yapay zekâ ile hava tahmini artık operasyonel, ama ızgarası '
                + '28 km (AIFS) ile 3 km (StormCast) arasında. Bir termal '
                + 'birkaç yüz metredir: bu modeller termalin değil, termal '
                + 'gününün tahminini verir.',
    fr2:          'Uçuşta öğrenme termali içinde bulur',
    fr2Text:      'Pekiştirmeli öğrenme gerçek uçuşlarda çalışıyor (2018, '
                + '2023). Ama araç termali ancak içine girince tanıyor; '
                + 'nereye bakacağını söyleyen bir önsel haritası yok.',
    fr3:          'Veriden haritalar ya ortalama ya gün',
    fr3Text:      'Uçuş verisinden çıkan sonuçlar ya iklimsel ortalama '
                + '(genelde nerede), ya gün düzeyinde evet/hayır (%81,2), ya '
                + 'da tahmin skoru olmayan bir belirleyici çalışması. Yüksek '
                + 'skor bildiren tek sinir ağı bağımsız testle doğrulanmadı.',
    frGapTitle:   'Boşluk',
    frGap:        'Belirli bir saat için hücre ölçeğinde termal olasılığı '
                + 'veren, gözlenen tırmanışlardan sürekli öğrenen ve '
                + 'tahminlerini önceden kaydedip sonra gerçek uçuşlarla '
                + 'puanlayan yayımlanmış bir sistem bulamadık. ThermalSense bu '
                + 'boşlukta duruyor. Skoru mütevazı (harita içi sıralamada '
                + '0,57 AUC) ve öyle raporlanıyor: boşluğun var olması, onu '
                + 'doldurmanın kolay olduğu anlamına gelmiyor.',
    tlMeta:       'Yalnızca bağlantısı açılabilen yayınlar alındı; her bağlantı '
                + '20 Kasım 2026’da açıldı. Liste kapsamlı değil, bir tarama. '
                + 'Pilotlara yönelik süzülme tahmin servisleri (SkySight, '
                + 'TopMeteo) rakip analizinde. Yıl, yayın yılıdır.',

    // appendix · references
    refTitle:     'Kaynakça',
    refIntro:     'Sunumdaki üçüncü taraf sonuçlarının, pazar rakamlarının, '
                + 'termal modelinin ve kronolojinin dayandığı yayınlar.',

    disclaimer:   'Üçüncü taraf sonuçları belirtilen yayınlardan alınmıştır, '
                + 'ThermalSense ile elde edilmemiştir. ThermalSense bir uçuş '
                + 'emniyeti aracı değildir; kalkış ve uçuş kararı her zaman '
                + 'pilota aittir.',
  },

  en: {
    docTitle:     'ThermalSense · Fly twice as long on thermals',
    skipToContent:'Skip to content',
    navLabel:     'Presentation sections',
    navTeam:      'Team',
    navSolution:  'How it works',
    navProduct:   'Product',
    navUses:      'Use cases',
    navMarket:    'Market',
    navCompete:   'Competition',
    navModel:     'Business model',
    navContact:   'Contact',
    navHorizon:   'Forecast horizon',
    openMap:      'Open the live map',
    openMapShort: 'Live map',
    openCompare:  'Open the raw data ↔ AI comparison',
    technical:    'Open the training panel',
    pct:          '{n}%',

    eyebrow:      'Aviation software · AI · Civil and dual-use',
    coverA:       'Free energy is in the air.',
    coverB:       'Fly twice as long on thermals.',
    coverLede:    'ThermalSense maps thermals before take-off, at 50-metre '
                + 'resolution.',
    coverCta:     'Give us 5 minutes of feedback',
    proof1Fig:    '4.3×',
    proof1:       'time aloft on thermals in NASA’s simulation.',
    proof2Fig:    '50 m',
    proof2:       'map resolution; weather models work in kilometres.',
    proof3Fig:    '2 h',
    proof3:       'ahead, forecasts verified against real flights.',
    coverNote:    'Twice as long: published results range 1.6×–4.3×. The map’s '
                + 'own contribution will be measured in the field trial.',
    coverStatus:  'Live: relearning every five minutes.',
    simAlt:        'Animation: aircraft cruising and circling over a dark map '
                 + 'grid; cells warm up where they circle',
    simCaption:    'An illustration, not live data. A soaring aircraft that '
                 + 'flies into a thermal it cannot see starts to circle, and '
                 + 'the cells beneath it warm with the thermal data it leaves. '
                 + 'That is exactly how the model learns.',
    simReveal:     'Show the hidden thermals',
    simHide:       'Hide the thermals',
    simPause:      'Pause',
    simPlay:       'Play',
    simCircling:   'circling',
    simCruising:   'cruising',
    simScale:      'thermal probability',
    low:           'low',
    high:          'high',

    liveNow:       ({ n }) => `ThermalSense is tracking ${n} active `
                            + `thermal${n === 1 ? '' : 's'} worldwide right now.`,
    teamTitle:    'Two founders, from zero to live.',
    teamIntro:    'Data pipeline, model, verification ledger and map: we wrote '
                + 'all of it, and we run it.',
    roleCofounder:'Co-founder',

    msTitle:      'Not an idea. A working system.',
    roadDone:     'done',
    msLiveWhen:   'August 2026',
    msLive:       'Live system',
    msLiveText:   'The model collects its own labels from open flight data and '
                + 'retrains itself.',
    msLedgerWhen: 'November 2026',
    msLedger:     'Verification ledger',
    msLedgerText: 'Every forecast is recorded in advance and scored against real '
                + 'flights.',
    msTerrainWhen:'November 2026',
    msTerrain:    '30 m terrain and a 3D view',
    msTerrainText: '30 m terrain in the model: +0.02–0.03 AUC ranking within a '
                + 'map.',
    msTurkeyWhen: '2027 · Q1',
    msTurkey:     'Data for Türkiye',
    msTurkeyText: 'OGN receivers at Babadağ and İnönü; data agreements for '
                + 'Turkish flight logs.',
    msFieldWhen:  '2027 · Q2–Q3',
    msField:      'Field trial with pilots',
    msFieldText:  'Real use with paraglider pilots at Babadağ and glider pilots '
                + 'at İnönü.',
    msUavWhen:    '2027 Q4 – 2028',
    msUav:        'UAV integration and flight test',
    msUavText:    'Map into GCS mission files; paired flights with and without '
                + 'it, with a platform partner.',
    trlNow:       'TRL {n} · today',
    trlTarget:    'Target TRL {n}',
    msMeta:       'TRL is our own assessment. 5: validated in a relevant '
                + 'environment. 6: shown with users in the field. 7: shown in an '
                + 'operational environment.',
    gapBlind:     'Blind search',
    gapBlindText: 'A spiral until a thermal turns up.',
    gapMap:       'Prior map',
    gapMapText:   'The search starts in the most likely cell.',
    solTitle:     'Don’t search for thermals. Know before take-off.',
    solIntro:     'A thermal is invisible: pilots and fixed-wing UAVs find one '
                + 'only once inside it, and every minute spent searching costs '
                + 'height or battery. ThermalSense shows it before take-off: '
                + 'software only, nothing fitted to the aircraft, no internet '
                + 'in flight.',
    sol1:         'Open data',
    sol1Text:     'Weather forecast, a 30 m terrain model and the sun’s position.',
    sol2:         'A model that learns',
    sol2Text:     'Every aircraft climbing in circles is an example. The model '
                + 'relearns every 5 minutes.',
    sol3:         'A map before the flight',
    sol3Text:     'Before take-off, on the pilot’s screen or the Ground Control '
                + 'Station (GCS).',
    evTitle:      'Proven: thermals multiply flight time.',
    evIntro:      'From published work; not obtained with ThermalSense.',
    ev1Fig:       '+60 min',
    ev1Who:       'NASA Dryden · flight test',
    ev1Text:      'A small fixed-wing UAV added 60 minutes aloft over 17 flights '
                + 'on thermals.',
    ev2Fig:       '2 → 8.6 h',
    ev2Who:       'NASA, Allen (2005) · simulation',
    ev2Text:      'A 2-hour fixed-wing UAV flew 8.6 hours on the yearly average '
                + 'with thermals.',
    ev3Fig:       '7.8 h',
    ev3Who:       'Penn State AutoSOAR · flight test',
    ev3Text:      'About 3 of 7.8 flight hours were spent climbing in thermals.',
    evSource:     'Source',

    prodTitle:    'Not on a slide. Live.',
    prodIntro:    'Pick where and when you fly; the most likely thermals light '
                + 'up on the map.',
    fact1Fig:     '1 click',
    fact1Unit:    'map',
    fact1Text:    'Click a point; the thermal map arrives in seconds.',
    fact2Fig:     '0',
    fact2Unit:    'extra hardware',
    fact2Text:    'Nothing is fitted to the aircraft; a browser or the GCS is '
                + 'enough.',
    fact3Fig:     '5 min',
    fact3Unit:    'relearning',
    fact3Text:    'Every five minutes it relearns from real flights.',
    scoreTitle:   'Measured result',
    scoreText:    'The measure: within the same day, region and hour, the '
                + 'probability of ranking a point with a climb above one '
                + 'without. 0.50 is a coin toss.',
    rowModel:     'ThermalSense model',
    rowSun:       'Sun angle alone',
    rowTerrain:   'Terrain alone',
    rowAlps:      'ThermalSense · Alps',
    rowIberia:    'ThermalSense · Iberia',
    scoreHonest:  'The model ranks better than any single input and reaches '
                + '0.61 where data is densest. Türkiye does not yet have enough '
                + 'data to measure.',
    scoreMeta:    'Micro AUC, 16 November 2026. 47,419 samples, 95% bootstrap '
                + 'intervals: model 0.539–0.601; terrain 0.493–0.557.',
    demoTitle:    'Raw data ↔ ThermalSense AI',
    demoText:     'On the left, the weather service’s single value; on the right, '
                + 'the 50-metre thermal map from the same data.',

    usesTitle:    'For everyone who flies on thermals.',
    usesIntro:    'Pilots first, then low-altitude fixed-wing UAVs.',
    perWho:       'Who',
    perNeed:      'Needs',
    perGets:      'What ThermalSense gives',
    per1:         'Paragliding',
    per1Who:      'Cross-country pilots, schools, tandem operators',
    per1Need:     'Which slope, which hour? Deciding before the day starts.',
    per1Gets:     'An hour-by-hour thermal map and thermal ceiling, for the '
                + 'pre-flight briefing.',
    per2:         'Gliding',
    per2Who:      'Gliding clubs, instructors, cross-country pilots',
    per2Need:     'Setting the day’s task and finding the first thermal.',
    per2Gets:     'The most likely cells along the route; one screen for the '
                + 'club’s daily briefing.',
    per3:         'Low-altitude fixed-wing UAV',
    per3Who:      'Civil and public UAV operators, platform makers',
    per3Need:     'Staying longer over the mission area on the same battery.',
    per3Gets:     'High-probability loiter points inside the mission area, '
                + 'loaded onto the GCS before flight. The aircraft does not '
                + 'leave its route.',
    per3Note:     'A fixed-wing UAV below roughly 3,000 m; rotary wings cannot '
                + 'use thermals.',
    segCivil:     'Civil use',
    segCivilItems: [
      ['Clubs and schools', 'Paragliding and gliding: the daily flight briefing.'],
      ['General Directorate of Forestry', 'Wildfire watch. The hot, dry days of '
        + 'highest fire risk are also the days of the strongest thermals.'],
      ['AFAD', 'Post-disaster damage assessment. A fixed-wing UAV sweeping a '
        + 'wide area stays over it longer.'],
      ['Energy, infrastructure, farming', 'Mapping, power line, pipeline and '
        + 'field inspection: long corridor missions.'],
    ],
    segPublic:    'Public safety · dual use',
    segPublicItems: [
      ['Coast Guard', 'Coastal monitoring.'],
      ['Gendarmerie, police', 'Search and rescue, and monitoring, in rural areas.'],
    ],
    segNote:      'Civil use first. Organisations are examples; no agreement yet.',

    mktTitle:     'A thermal layer for a USD 4.15 B market.',
    mktIntro:     'We sell software added to flight planning, not aircraft.',
    tamLabel:     'Broad market · TAM',
    tamFig:       'USD 4.15 B',
    tamWhat:      'Global UAV software market, 2025',
    tamText:      '~8% a year; USD 8.30 B by 2034.',
    samLabel:     'Direct market · SAM',
    samFig:       'USD 472 M',
    samWhat:      'Drone flight-planning software, 2025',
    samText:      '6.63% a year; USD 740 M by 2032. Our layer.',
    somLabel:     'First step · SOM',
    somFig:       'Türkiye',
    somWhat:      'Pilots, clubs, a first public pilot project',
    somText:      'Babadağ alone: 224,000 paragliding flights by the end of '
                + 'October 2023. A revenue figure after customer interviews.',
    mktPlayers:   'Price anchor: soaring forecasts for pilots sell at 70–150 '
                + 'USD/EUR a year (SkySight USD 89; TopMeteo EUR 67.90–139.90).',
    mktMeta:      'Sources: Intel Market Research (Aug 2026), 360iResearch (Jan '
                + '2026), Sözcü (Nov 2023). Report definitions differ; figures '
                + 'show size, not precision.',

    cmpTitle:     'This hour, at 50 metres. No competitor has it.',
    cmpIntro:     'Each competitor in its own column. Cells we could not verify '
                + 'are “—”.',
    cmpColUs:     'ThermalSense',
    cmpColSkysight:'SkySight',
    cmpColTopmeteo:'TopMeteo',
    cmpColWindy:  'Windy',
    cmpColWeglide:'WeGlide hotspots',
    cmpColKk7:    'thermal.kk7.ch',
    cmpColArdusoar:'ArduSoar',
    cmpRowWhat:   'What it gives',
    cmpRowToday:  'For today, at this hour?',
    cmpRowRes:    'Spatial resolution',
    cmpRowLearn:  'Learns from observed climbs',
    cmpRowAudit:  'Public verification',
    cmpRowUser:   'Target user',
    cmpRowPrice:  'Price',
    cmpYes:       'Yes',
    cmpDash:      '—',
    cmpWhatUs:    'Thermal probability for a given hour',
    cmpWhatSoar:  'Soaring weather forecast',
    cmpWhatNwp:   'General weather forecast',
    cmpWhatHotspot:'Thermal hotspot maps',
    cmpWhatKk7:   'Thermal maps from flight logs',
    cmpWhatOnboard:'Thermal detection in flight',
    cmpTodayClim: 'No: a climatology',
    cmpTodayOnboard:'Only while flying',
    cmpResUs:     '50 m cells',
    cmpResNwp:    'Kilometre-scale model grid',
    cmpResOnboard:'Only where the aircraft is',
    cmpLearnUs:   'Yes, every 5 minutes',
    cmpLearnNone: 'No published loop found',
    cmpLearnHotspot:'Yes, from uploaded flights',
    cmpLearnKk7:  'Yes, from IGC logs',
    cmpLearnOnboard:'Within one flight, not kept',
    cmpAuditUs:   'Tamper-proof ledger, score per horizon',
    cmpAuditNone: 'None found',
    cmpUserUs:    'Pilot, club, UAV operator',
    cmpUserSoar:  'Glider and paraglider pilots',
    cmpUserNwp:   'General public',
    cmpUserPilot: 'Soaring pilots',
    cmpUserOnboard:'Autopilot',
    cmpPriceUs:   'To be set with customers',
    cmpPriceSkysight:'USD 89/yr',
    cmpPriceTopmeteo:'EUR 67.90–139.90/yr',
    cmpPriceNwp:  'Free / subscription',
    cmpPriceKk7:  'Free (CC BY-NC-SA)',
    cmpPriceOnboard:'Open source',
    cmpNote:      'ArduSoar is a complement: it finds a thermal in flight, and the '
                + 'map tells it where to look. Prices from vendor pages, November '
                + '2026.',
    advTitle:     'Our edge',
    adv1:         'Data that grows by itself',
    adv1Text:     'Grows with millions of open flight records a day. A rival would '
                + 'need a fleet.',
    adv2:         'Forecasts that audit themselves',
    adv2Text:     'Every forecast is recorded in advance and scored against real '
                + 'flights.',
    adv3:         'Software only',
    adv3Text:     'No hardware, no internet in flight. Runs on a single server.',

    bmcTitle:     'Business model canvas',
    bmcIntro:     'A hypothesis, updated after every customer interview.',
    bmcPartnersT: 'Key partners',
    bmcPartners: [
      'Open Glider Network: open thermal telemetry',
      'Copernicus and Open-Meteo: terrain and weather data',
      'Paragliding and gliding clubs: test ground, feedback',
      'Platform and GCS makers: integration',
    ],
    bmcActivitiesT: 'Key activities',
    bmcActivities: [
      'Retraining the model on real flights every 5 minutes',
      'Recording forecasts in advance and scoring them afterwards',
      'Integration with flight-planning and GCS software',
    ],
    bmcResourcesT: 'Key resources',
    bmcResources: [
      'A data pipeline that labels itself, and the flight archive',
      'The verification ledger',
      '30 m terrain processing and the model stack',
    ],
    bmcValueT:    'Value proposition',
    bmcValue: [
      'Pilot: before take-off, where the lift is most likely today, at this hour',
      'UAV operator: longer over the mission area, with no extra hardware',
      'Institution: forecasts recorded in advance and scored afterwards, auditable',
    ],
    bmcRelationsT:'Customer relationships',
    bmcRelations: [
      'Direct feedback with clubs and pilots',
      'Joint pilot projects with institutions',
    ],
    bmcChannelsT: 'Channels',
    bmcChannels: [
      'Web app (the live map)',
      'Clubs, schools and the air sports federation',
      'Plug-in for GCS and flight-planning software (planned)',
    ],
    bmcSegmentsT: 'Customer segments',
    bmcSegments: [
      'Paraglider pilots, schools and tandem operators',
      'Gliding clubs and pilots',
      'Civil public UAV operators (forestry, disaster response)',
      'Public safety (dual use)',
    ],
    bmcCostsT:    'Cost structure',
    bmcCosts: [
      'Team',
      'Cloud server: a single two-core server today',
      'Data: free sources today; commercial use needs a weather-data '
        + 'subscription',
      'Field trials and flight tests',
    ],
    bmcRevenueT:  'Revenue streams · hypothesis',
    bmcRevenue: [
      'Pilot subscription (today’s anchor: 70–150 USD/EUR a year)',
      'Club and school licence',
      'Enterprise licence or project-based contract',
      'Integration licence for platform makers',
    ],

    contactTitle: 'Give us 5 minutes.',
    contactText:  'If you are a pilot or an engineer, tell us what is missing. No '
                + 'sales; a short call.',
    contactCta:   'Set up a call by email',
    contactSubject:'ThermalSense · 5 minutes of feedback',
    contactInvest:'For investors: we are raising pre-seed and looking for a '
                + 'pilot-project partner.',
    partnersTitle:'Organisations we want to talk to',
    pgField:      'Field and users',
    pgFieldItems: ['Paragliding clubs at Babadağ and Ölüdeniz', 'THK İnönü (gliding)'],
    pgCivil:      'Civil public bodies',
    pgCivilItems: ['General Directorate of Forestry (OGM)', 'AFAD (disaster and emergency management)'],
    pgSecurity:   'Public safety',
    pgSecurityItems: ['Turkish Coast Guard', 'Gendarmerie General Command'],
    pgIndustry:   'Industry: platforms and GCS',
    pgIndustryItems: ['TUSAŞ', 'HAVELSAN', 'Baykar', 'STM'],
    partnersNote: 'No agreement yet. Learn first, then a pilot project.',

    appTitle:     'Appendix: technical evidence',
    appIntro:     'The measurements behind the presentation, each with its '
                + 'interval and its source.',

    hzTitle:      'How far ahead, and how accurate?',
    hzIntro:      'Every forecast is written to a tamper-proof ledger before its '
                + 'time, and scored afterwards against the aircraft that '
                + 'actually flew there. The table is the last 30 days of that '
                + 'ledger; no row was picked after the fact.',
    hzColHorizon: 'Horizon',
    hzColPooled:  'Telling thermal places and hours apart (AUC)',
    hzColHit:     'Climbs landing in the hotspot (chance: 20%)',
    hzColWithin:  'Ranking within one map (AUC)',
    hzColN:       'Forecasts scored with traffic',
    hzMin:        '{n} min',
    hzHour:       '{n} h',
    hzPendingRow: 'Being measured',
    hzPending:    'The 6-hour horizon was added to the ledger on 17 November '
                + '2026; by 19 November it had only 8 forecasts with traffic to '
                + 'score, too few to read. We do not write a number for a '
                + 'horizon we have not measured.',
    hzReadTitle:  'Reading',
    hzRead:       'Out to 2 hours, the model tells apart where and when '
                + 'thermals will be with an AUC of 0.69–0.72, and that does not '
                + 'fall with the horizon. At 3 hours it drops to 0.58: still '
                + 'above a coin toss, but with a wide interval. Hits on the '
                + 'hotspot cells inside one map are clearly above chance (20%) '
                + 'at 15 and 30 minutes; from 1 hour the point estimate is at '
                + 'or just below chance (18–20%) and the interval spans it. Our '
                + 'honest claim today: a reliable answer for pre-flight '
                + 'planning to “where and when are there thermals” out to 2 '
                + 'hours, and half an hour for cell-scale position. Extending '
                + 'cell-scale accuracy is our next technical goal.',
    hzMeta:       'Verification ledger, last 30 days, 19 November 2026. Square '
                + 'brackets are 95% bootstrap intervals. Hotspot: the 20% of '
                + 'cells with the highest probability on the map. AUC 0.50 is '
                + 'a coin toss. Most forecasts have no traffic to score them '
                + 'against; they count as “unverifiable” and are left out.',

    gainTitle:    'How much longer in the air?',
    gainIntro:    'The arithmetic is simple: time spent with the motor off '
                + 'does not draw on the battery. If a fraction f of the flight '
                + 'is unpowered, the same battery keeps the aircraft up about '
                + '1 / (1 − f) times as long. What grows is time over the '
                + 'mission area, not range.',
    gainBase:     'Nominal time aloft',
    gainShare:    'Unpowered share (f)',
    gainResult:   'With thermals',
    gainTimes:    '{x}×',
    gainHours:    '{h} h',
    gainExtra:    '+{h} h aloft',
    gainPct:      'flight time +{n}%',
    gainRefAuto:  'AutoSOAR: share spent climbing in thermals',
    gainRefNasa:  'NASA simulation: yearly average',
    gainChartAlt: 'Curve of the time-aloft multiplier against the unpowered share',
    gainAssume:   'Assumption: avionics and payload draw are ignored; including '
                + 'them lowers the multiplier.',
    gainHonestTitle: 'This is arithmetic, not a measurement.',
    gainHonest:   'We have not yet measured how much ThermalSense raises f. '
                + 'Our hypothesis: a prior map shortens the time spent '
                + 'searching, and every minute saved adds to f. Measuring that '
                + 'is the job of the field-trial and flight-test milestones. We '
                + 'did not average the three publications into one number: one '
                + 'measures minutes added in a flight test, one a yearly '
                + 'simulation, one the unpowered share.',

    tlTitle:      'How thermal prediction got here.',
    tlIntro:      'Four routes have been tried to know where a thermal is: '
                + 'compute its physics, forecast the weather with AI, let the '
                + 'aircraft find it in flight, and build maps from observed '
                + 'flights. Below, each step with its publication, in order of '
                + 'publication year. No result here except the last row was '
                + 'obtained with ThermalSense.',
    tlTrackPhysics: 'Physics and simulation',
    tlTrackOnboard: 'Finding it in flight',
    tlTrackData:  'Maps from flight data',
    tlTrackWeather: 'AI weather forecasting',
    tlTrackUs:    'ThermalSense',
    tlLenschowT:  'The thermal becomes something measured',
    tlLenschow:   'Research-aircraft measurements examined the structure of '
                + 'thermals in the convective boundary layer and their role in '
                + 'its transport. The physical footing for later thermal models.',
    tlWharingtonT:'Reinforcement learning meets soaring',
    tlWharington: 'Work in Melbourne (RMIT) tried reinforcement learning for '
                + 'centring a soaring aircraft in a thermal. In simulation only.',
    tlNasaT:      'Field evidence: +60 minutes',
    tlNasa:       'At NASA Dryden a small fixed-wing UAV used thermals '
                + 'autonomously over 17 flights and added 60 minutes to its '
                + 'time aloft. It found each thermal by measuring it once inside.',
    tlRl2016T:    'Learning to soar in turbulent thermals',
    tlRl2016:     'Reinforcement-learning agents trained in a simulation of '
                + 'convective turbulence learned to climb in thermals, and '
                + 'identified the sensory cues that suffice to guide soaring.',
    tlRl2018T:    'A learned policy on a real glider',
    tlRl2018:     'A glider with a 2 m wingspan learned to climb in thermals '
                + 'from its own pooled flight experience over several days in '
                + 'the field. Its cues: vertical wind acceleration and roll-wise '
                + 'torque.',
    tlAutopilotT: 'Autonomous soaring in an open-source autopilot',
    tlAutopilot:  'ArduSoar brought thermal detection to a widely used '
                + 'open-source autopilot. Microsoft Research’s POMDP-based '
                + 'controller was flight-tested on two small fixed-wing UAVs '
                + 'thermalling at once. Penn State’s AutoSOAR spent about 3 of '
                + '7.8 flight hours climbing in thermals. All three find the '
                + 'thermal in flight.',
    tlStorksT:    'A European uplift map from bird tracks',
    tlStorks:     'Random forests trained on white stork GPS tracks and static '
                + 'landscape features alone (topography, land cover) produced '
                + 'a Europe-wide map of uplift probability. No weather data '
                + 'was used; it is not a forecast for any given day.',
    tlSoarnetT:   'A neural network from pilots’ logs',
    tlSoarnet:    'A master’s thesis trained a neural network with thermals '
                + 'from pilots’ published flight logs as labels and weather '
                + 'and terrain as inputs. The reported 0.98 F1 is on the '
                + 'training and validation sets; no independent test result '
                + 'is given.',
    tlXcT:        'Press on, or climb?',
    tlXc:         'The University of Stuttgart’s hierarchical '
                + 'reinforcement-learning policy decides between covering '
                + 'distance and climbing in a thermal on a cross-country '
                + 'flight. Trained in simulation, it was flight-tested on '
                + 'embedded hardware aboard an autonomous glider.',
    tlGraphcastT: 'AI in global weather forecasting',
    tlGraphcast:  'GraphCast produced a 10-day global forecast in under a '
                + 'minute and beat ECMWF’s deterministic model on 90% of 1,380 '
                + 'verification targets. Its grid is 0.25° (about 28 km); a '
                + 'thermal is a few hundred metres across.',
    tlDayclassT:  'Day level: will there be thermals today?',
    tlDayclass:   'A random forest trained on ten years of flights at UK '
                + 'gliding clubs predicted, with 81.2% accuracy, whether at '
                + 'least one flight on a day would soar in thermals. The answer '
                + 'is per day; there is no “where”.',
    tlHotspotsT:  'Crowd-sourced thermal climatology',
    tlHotspots:   'WeGlide turned over ten million thermals uploaded by its '
                + 'users into 25 hotspot maps of Central Europe: five times of '
                + 'day × five wind directions. thermal.kk7.ch likewise builds '
                + 'its maps from IGC flight logs. Both say “where, usually”, '
                + 'not “where, today at this hour”.',
    tlVultureT:   'A drifting thermal, vulture-inspired',
    tlVulture:    'Deep reinforcement learning learned to climb in a thermal '
                + 'drifting in 0–6 m/s of horizontal wind, and the learned '
                + 'behaviour was compared with vultures’. In a simplified '
                + 'simulation; no flight test.',
    tlStormcastT: 'AI reaches the kilometre scale',
    tlStormcast:  'NVIDIA’s StormCast emulates NOAA’s 3 km '
                + 'convection-allowing model (HRRR) with a diffusion model: an '
                + 'hourly step and dense vertical levels in the boundary layer. '
                + 'Convective cloud clusters become visible; individual thermals '
                + 'are still below the grid spacing.',
    tlAifsT:      'An AI weather model goes operational',
    tlAifs:       'ECMWF took its AI forecasting system, AIFS, into operations '
                + 'beside its physics-based model on 25 February 2025; the '
                + 'ensemble version followed on 1 July 2025. Grid spacing 28 km.',
    tlLesT:       'Thermal-resolving simulation on GPUs',
    tlLes:        'DALES, the Dutch large-eddy simulation (LES) model that can '
                + 'resolve individual thermals, was ported to A100 and H100 '
                + 'GPUs. Computing thermals from physics is getting faster, but '
                + 'it remains a separate, costly run for every site and day.',
    tlParaglidersT: 'Paragliders as convection sensors',
    tlParagliders:'1.47 million climbs were extracted from 110,730 paragliding '
                + 'flights in France, 2017–2024. In the warm season, at midday '
                + 'over low mountains, thermal ceiling came out at 123.6 m per '
                + '°C of temperature–dew point spread: within 1% of the '
                + 'theoretical condensation level (125 m/°C). No machine '
                + 'learning and no forecast score; the aim is to find the '
                + 'predictors.',
    tlUsT:        'A map that learns from observed climbs and scores itself',
    tlUs:         'A model that gives a thermal probability per 50 m cell for '
                + 'a given hour, retrains every five minutes on thermal '
                + 'telemetry from worldwide, and writes every forecast to a '
                + 'ledger before its time, scoring it afterwards against real '
                + 'flights. Its score and verified horizon are above, with '
                + 'confidence intervals.',
    frTitle:      'Where the frontier is today',
    fr1:          'Weather models see the thermal day',
    fr1Text:      'AI weather forecasting is now operational, but its grid runs '
                + 'from 28 km (AIFS) to 3 km (StormCast). A thermal is a few '
                + 'hundred metres across: these models forecast the thermal '
                + 'day, not the thermal.',
    fr2:          'Learning in flight finds it from inside',
    fr2Text:      'Reinforcement learning works on real flights (2018, 2023). '
                + 'But the aircraft recognises a thermal only once inside it; '
                + 'it has no prior map telling it where to look.',
    fr3:          'Data-driven maps give an average or a day',
    fr3Text:      'Results from flight data are either a climatology (where, '
                + 'usually), a per-day yes/no (81.2%), or a study of '
                + 'predictors with no forecast score. The one neural network '
                + 'reporting a high score was not checked on an independent test.',
    frGapTitle:   'The gap',
    frGap:        'We found no published system that gives a cell-scale '
                + 'thermal probability for a given hour, learns continuously '
                + 'from observed climbs, and records its forecasts in advance '
                + 'to score them later against real flights. ThermalSense sits '
                + 'in that gap. Its score is modest (0.57 AUC ranking within a '
                + 'map) and reported as such: that a gap exists does not mean '
                + 'it is easy to fill.',
    tlMeta:       'Only publications with a resolvable link were taken; every '
                + 'link was opened on 20 November 2026. The list is a survey, '
                + 'not exhaustive. Soaring forecast services for pilots '
                + '(SkySight, TopMeteo) are under Competition. The year is the '
                + 'year of publication.',

    refTitle:     'References',
    refIntro:     'The publications behind the third-party results, the market '
                + 'figures, the thermal model and the timeline.',

    disclaimer:   'Third-party results are taken from the publications cited '
                + 'and were not obtained with ThermalSense. ThermalSense is not '
                + 'a flight safety tool; the decision to launch and fly always '
                + 'rests with the pilot.',
  },
};

if (import.meta.env?.DEV) {
  const tr = Object.keys(STRINGS.tr);
  const en = new Set(Object.keys(STRINGS.en));
  const missing = [
    ...tr.filter(k => !en.has(k)).map(k => `en.${k}`),
    ...[...en].filter(k => !(k in STRINGS.tr)).map(k => `tr.${k}`),
  ];
  if (missing.length) console.warn('[landing] strings missing:', missing.join(', '));
  // List items: both languages must have the same number, or one language
  // silently shows a shorter list.
  const short = tr.filter(k => Array.isArray(STRINGS.tr[k])
    && STRINGS.tr[k].length !== STRINGS.en[k]?.length);
  if (short.length) console.warn('[landing] list lengths differ:', short.join(', '));
}

export function translateLanding(lang, key, vars) {
  const entry = STRINGS[lang]?.[key] ?? STRINGS[DEFAULT_LANG][key] ?? key;
  if (typeof entry === 'function') return entry(vars ?? {});
  if (!vars || Array.isArray(entry)) return entry;
  return entry.replace(/\{(\w+)\}/g, (m, name) => (vars[name] ?? m));
}
