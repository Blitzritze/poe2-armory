# Yapay zekâ değerlendirmesi için bilgiler

Genel kurallar; build bölümünü kurulum yazar.

## Build (henüz kurulmadı)
- Uygulamadaki kurulum, rehberini ister ve build kurallarını buraya yazar.

## Mekanikler (oyunda doğrulandı)
- **Direnç cezası**, **şu anda bulunduğun** perdeye bağlıdır: Perde 1: 0, Perde 2: −10, Perde 3: −20 (ikisi de doğrulandı). Sonrası varsayım: her perde için −10, endgame’de −60. Sınır %75’tir. Kaosta şu anda ceza yok.
- **1 Güç = +2 Can** (doğrulandı). Her seviyede yaklaşık +12 can.
- **Nitelik tuzağı:** çıkardığın bir eşya Str/Dex/Int veriyorsa kuşandığın diğer eşyalar kullanılamaz hâle gelebilir. Uygulama bunu hesaplar ve seni uyarır.
- Her charm bir charm yuvası ister, en fazla 6: 1–2 tanesi kemerden, birer tane de Medallion görevinden (Perde 2), Notable Hunter's Talisman’dan (ağaçta veya muskada), aktif silahtaki Rune of Liberation’dan ve zırhtaki Idol of Maxarius’tan. Uygulama bunları sayar.

## Craft kuralları 1.0
- **Transmutation**: beyaz → Magic (1 özellik). **Augmentation**: Magic eşyaya bir özellik ekler. Prefix veya suffix eksikse eksik olan **kesin** gelir. Magic: en fazla 1 prefix + 1 suffix.
- **Regal**: Magic → Rare (+1 rastgele özellik). **Exalted**: Rare +1 özellik. Bütün prefix’ler doluysa **kesin** suffix gelir (tersi de geçerli). Rare: en fazla 3 + 3.
- **Alchemy**: beyaz/Magic → 4 özellikli Rare, eski özellikler silinir. Yalnızca eşya seviyesi yüksek base’lerde kullan, yoksa sadece zayıf tier’lar gelir.
- **Chaos Orb**: rastgele bir özelliği siler ve bir tane ekler. Exalted ve Chaos **takas parasıdır**, hikâyede idareli kullan.
- **Divine, Annulment, Fracturing, Vaal** endgame’e kalsın. Vaal eşyayı corrupt eder ve risklidir.
- **Essence’lar** (Lesser/normal/Greater): Magic eşyayı Rare yapar ve belirli bir özellik ekler. Eşyada aynı gruptan bir özellik varsa **işe yaramaz**. Perfect essence’lar yalnızca Rare eşyada çalışır. Örnekler: Insulation = ateş direnci, Thawing = soğuk, Grounding = yıldırım, Body = can, Enhancement = savunma %, Sorcery = Spell Damage (staff’ta %38–43 more).
- **Artificer's Orb**: silah/staff/zırh için soket (iki elli silahlar ve gövde zırhı ikişer, miğfer/eldiven/çizme birer). **Rünler** geri çıkarılamaz, yalnızca üzerine yazılır.
  - Lesser Desert/Glacial/Storm: zırhta +%10 ateş/soğuk/yıldırım (“Lesser” olmayan Storm: +%14).
  - Lesser Body: zırhta +30 can.
  - Lesser/normal Iron: staff’ta +%25/+%40 Spell Damage.
- **Kale malzemeleri** (1.0.0c’den beri: Sanguar Resin = silah, Sanguar Thread = zırh/kemer, Sanguar Oil = yüzük/kolye; öncesinde Crimson Copper/Leather/Silver): Reforging Bench’te seçtiğin bir özelliğin tier’ını yükseltir. Yalnızca **eşya seviyesi 35**’e kadar. Sonrasında eşya **fractured** olur ve **her eşyada yalnızca bir kale malzemesi** kullanılabilir.
- **Gnawed Jawbone/Rib/Collarbone** (silah/zırh/takı ve kemer): eşya seviyesi 64’e kadar Rare eşyalarda Desecration. **Well of Souls**’ta **3 özellikten 1’ini** seçersin. Boş yer gerekir, yoksa rastgele bir özelliğin yerine geçer. Bir eşyada yalnızca bir desecrated özellik olabilir.
- Kalite: Whetstone yalnızca saldırı silahlarında. Armourer's Scrap endgame’e kalsın. **Soketi veya kalitesi** olan eşyaları satmak yerine **parçala**, böylece Shard alırsın.
- Seviye atladığında satıcıların malları değişir. Rehberdeki satıcı regex’leri arama metinlerindedir.

## Yamalar
- 1.0.0’dan beri değişenler patch-status.md içinde (uygulama bu dosyayı her soruyla birlikte gönderir).

## Oyuncunun tercihleri
- Kısa ve net kararlar ister. Bazen önerilenden farklı karar verir, bu sorun değil.
- Beyaz eşyaları ve build’e uymayan eşyaları yalnızca kısaca geç.
