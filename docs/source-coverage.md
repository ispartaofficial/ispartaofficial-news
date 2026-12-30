# Isparta kaynak kapsamı

22 Ekim 2026. Kapsam bütün ilçelerden yerel haber ve kamu duyuruları ile üniversite/kültür sanat içerikleridir. Araştırma, haber yazımı ve sosyal yayın ayrı aşamalardır. Araştırma aşaması sosyal paylaşım yapmaz; yayın ayrı `publish` işindedir.

## İncelenmiş içerik okuyucuları: 29

| Grup | Kaynaklar |
|---|---|
| Yerel basın | Bomba32, Demokrat32, Uyan32, Haber32, Kanal32, Ajans32 |
| İl kaynakları | Isparta Belediyesi, Isparta Valiliği, Isparta İl Kültür ve Turizm Müdürlüğü |
| Üniversite | SDÜ takvimi, SDÜ SKS duyuruları; ISUBÜ takvimi, SKS, Toplumsal Katkı ve resmî etkinlik duyuru arşivi |
| Biletli etkinlik | Bubilet Isparta |
| Kaymakamlık | Aksu, Atabey, Eğirdir, Gelendost, Gönen, Keçiborlu, Senirkent, Sütçüler, Şarkikaraağaç, Uluborlu, Yalvaç, Yenişarbademli |
| İlçe belediyesi | Isparta Gönen Belediyesi, Keçiborlu Belediyesi, Senirkent Belediyesi |

Yerel basın listelerinde her turda en yeni 12 haber bağlantısı okunur (genel üst sınır 12). 29 Ekim 2026 durum verisinde Bomba32 haberleri en yeni dört bağlantı içinde çoğunlukla 0–2 saat kalıyor, ardından `not_reobserved_current_run` ile bekliyordu. Aynı haberi başka incelenmiş kaynak o turda gösterirse ilk kayıt yeniden görülmüş sayılır; yalnız bu bekletme kalkar, içerik ve doğrulama bekletmeleri korunur.

5 Kasım 2026'da Demokrat32 ve Uyan32 eklendi; `config/research-sources.json` bununla 34 okuyucu içerir. İkisi de Bomba32 ile aynı yayın altyapısını kullanır. Bomba32 okuyucusu değiştirilmeden ikisinden de 12'şer güncel haber hatasız okudu; yayıma uygun olmayanları yerellik, hassasiyet ve geçerlilik kuralları bekletti. Uyan32 ilçe ve spor haberi de verir. İkisi de yerel basın gibi her haberde Isparta yerelliğini kanıtlamak zorundadır (`isparta/runtime.py` `PRESS`). Kaynak fotoğrafları yalnız kendi `<site>com.teimg.com/<site>-com/uploads/` yolundan kabul edilir; bu sunucuların robots.txt dosyası okumaya izin verir.

26-31 Ekim 2026'da 20 haber yalnız listeden düştüğü için yayımlanamadı. Artık yayımlanmamış, son 48 saatteki haberler kaynak başına en çok 6 tanesiyle kendi adresinden aynı okuyucu ve aynı kurallarla yeniden okunur. Sayfa açılmazsa yalnız o haber `not_reobserved_current_run` ile bekler; kaynağın diğer kartları etkilenmez.

İlçe portallarında hem haber hem duyuru bağlantıları sınırlı sayıda okunur. Uzun haber listesi duyuruları gizlemez. Duyuru yükleme tarihi, ihale/başvuru son tarihi veya hizmetin geçerlilik süresi sayılmaz. Belgenin içeriği henüz doğrulanmamışsa duyuru bekletilir. Eski resmî haberler, aynı site yeni tarihle açıldı diye güncellenmiş sayılmaz.

Aksu ve Gönen başka illerde de bulunduğundan resmî alan adı ile makalenin/liste sayfasının kurum kimliği birlikte kontrol edilir. Gönen Kaymakamlığı için `ispartagonen.gov.tr`, Isparta Gönen Belediyesi için e-Devlet'te kayıtlı `gonen.bel.tr` kullanılır. `gonen.gov.tr` Balıkesir kaynağıdır ve bu listeye alınmaz. Kurumun Isparta adresi, başka ildeki bir etkinliği veya ulusal duyuruyu kendiliğinden yerel yapmaz.

Üniversite arşivinde özgün yayım tarihi ve açıkça etiketlenmiş etkinlik günü/saat/mekân ayrı okunur. Tarih yılı veya saat aralığı belirsizse başlangıç uydurulmaz. Üniversite dışı şehirdeki programlar yerel etkinlik sayılmaz. Ücretsiz servis, etkinliğin ücretsiz olduğu anlamına gelmez. Afişteki yazı okunmadıysa okunmuş gibi kabul edilmez.

## 24 Aralık 2026: SDÜ haberleri, İl Özel İdaresi ve İl Millî Eğitim Müdürlüğü

Sahip'in ofis sohbetindeki sözü (24 Aralık 2026): "Sdü ve aç Seferihisar adayı için,
Isparta için il özel idareden izin aldım görsellere kullanabilirsin kaynak belirterek.
İl milli eğitim müdürlüğüne de izin aldım orayı da ekleyebilirsin."

Üç kaynak eklendi; etkin okuyucu sayısı 36'dan 39'a çıktı (`isparta/research.py` üst
sınırı 40). Üçü de mevcut `archive_article` okuyucusuyla, yalnız ayar ve küçük,
testli seçeneklerle okunur (`tests/test_institution_sources.py`):

- `sdu-haber` (`w3.sdu.edu.tr/haber-arsivi`): robots haber sayfalarına izin verir.
  Tarih liste kartının ayrı hücresindedir; yeni `listing_card_selector` seçeneği
  başlık/tarih bağını tek karta genişletir, iki farklı habere bağlantı içeren kart
  hiç kayıt vermez. Ayrıntı sayfasında yalnız "Güncelleme Tarihi" vardır; yayım
  tarihi olarak hiç kullanılmaz, yayım tarihi liste kartından gelir.
- `ispartaozelidare` (`www.ispartaozelidare.gov.tr/haberler`): Isparta Belediyesi ve
  Valilik ile aynı portal yapısı; tarih ayrıntı sayfasında da yazar. Fotoğraf izni
  için bkz. [kaynak görselleri](source-images.md).
- `isparta-meb` (`isparta.meb.gov.tr`, `rss_duyurular.xml`): yeni `listing_format: rss`
  seçeneği RSS öğelerinin yalnız başlık ve bağlantısını okur; yalnız haber kategorisi
  (`1`) alınır, atama/norm listesi gibi duyurular (`2`) alınmaz. Akıştaki `pubDate`
  sayfanın güncelleme saatidir, tarih sayılmaz; yayım tarihi ayrıntı sayfasındaki
  "Yayın :" damgasından okunur. robots.txt genel (`*`) kural koymaz; ClaudeBot,
  GPTBot gibi yapay zekâ botlarını adıyla yasaklar. Fabrika kendi dürüst kullanıcı
  aracısıyla (`IspartaOfficial/0.1`) ve robots.txt'ye uyarak okur; başka bir bot
  taklit edilmez, kullanıcı aracısı gizlenmez. Sahip kurumdan izin aldığını beyan
  etti; beyan kaynak tanımında `access_permission` olarak kayıtlıdır.

Yerellik: SDÜ ve MEB haberleri çoğu zaman şehir adını tekrar etmez. Kaynak
tanımındaki `locality_pattern` kurumun kendini andığı ifadeyi (SDÜ: "Süleyman Demirel
Üniversitesi", "SDÜ", "Üniversitemiz"; MEB: "İl Millî Eğitim Müdürlüğü/Müdürü") yerellik
kanıtı sayar. Başka bir şehir adı geçen haber yine `Isparta_locality_unconfirmed` ile
bekler. Etkinlik/duyuru geçerliliği, hassas içerik ve çocuk haberi kuralları aynen
uygulanır. Bulut (GitHub Actions) erişimi bu üç kaynak için ilk zamanlanmış
araştırmada ayrıca izlenecek; yerel denetim bulut erişimi kanıtı değildir.

## Ayrı topluluk keşfi

ISUBÜ'nün resmî öğrenci toplulukları dizini düzenli araştırmaya eklenmiştir. Dizinin incelenen örneğinde 74 topluluk vardır. Yalnız topluluk adları ve resmî dizin adresi raporlanır; öğrenci başkanı/danışman kişi adları dışa aktarılmaz. Bu kayıtlar etkinlik veya haber değildir ve içerik havuzuna eklenmez. Topluluk sayısı zamanla değişebilir.

SDÜ topluluk dizini, SKS alan adındaki zaman aşımı nedeniyle doğrulanmış keşif kanalı sayılmaz. Topluluk Instagram hesapları veya diğer yerel Instagram sayfaları henüz ayrı bir Isparta Meta bağlantısıyla okunmamaktadır.

## Etkinleştirilmeyen kaynak adayları

- Aksu Belediyesi için Antalya'daki `aksu.bel.tr` kullanılmaz. Isparta kaynağı adayı `aksubelediyesi.bel.tr` güvenli otomatik okuma kontrolünde HTTP 404 verdi.
- Atabey, Sütçüler, Şarkikaraağaç, Uluborlu ve Yenişarbademli belediye adaylarının robots/sayfa okuma zinciri HTTP 404 ile tamamlanamadı. Bu, belediyenin sitesinin tarayıcıda hiç açılmadığı iddiası değildir; üretim okuyucusu için gerekli erişim doğrulanmadı.
- Gelendost belediye alan adı adayı DNS/URL doğrulamasını geçemedi; çalışan belediye kaynağı sayılmadı.
- Yalvaç Belediyesi adayında robots yönlendirmesi onaylanan alan dışına çıktı; güvenlik kontrolü korunarak okuyucu kapalı tutuldu.
- Eğirdir Belediyesi ana sayfası okunabildi; örnek haber ayrıntısında başlık ve özgün tarih alanları boştu. İlgisiz sayfa metni doğru haber gövdesiymiş gibi eklenmedi.

Kaynak adaylarının adres ve teknik sonuçları `config/source-candidates.json` içindedir. Bu listede bulunmak, kaynağın araştırmada etkin veya bulutta sağlıklı olduğu anlamına gelmez. Sertifika/robots güvenliği, erişim engelleri veya oturum gereksinimi aşılmaz.

## Çalışma ve kanıt

İçerik okuyucuları `config/research-sources.json` içinde, dizin keşfi aynı dosyanın `discovery_sources` bölümündedir. Rapor içerik sağlığını `source_health`, dizin sağlığını `discovery_health` altında ayrı tutar. `parsed`, kaynağın o turda kayıt verdiğini; `partial`, ayrıntıların bir kısmında hata olduğunu; `failed`, okuma/ayrıştırmanın tamamlanamadığını gösterir. Eksik alanları nedeniyle bekletilen içerikler ayrıca gerekçelendirilir.

Yayıncının kendi bölüm etiketi (JSON-LD `articleSection` veya breadcrumb) reklam, sponsorlu, tanıtım, ilan ya da basın bülteni ise makale `advertorial_section` ile bekletilir. 29 Ekim 2026'da Bomba32'nin "Reklam Manşet20" bölümündeki bir firma tanıtımı haber olarak yayımlanmıştı. Gövdedeki tanıtım dili tek başına ölçüt değildir; makalenin kendi başlığına giden breadcrumb bağlantısı bölüm sayılmaz.

Bölüm etiketi olmayan satış metinleri `promotional_copy_requires_review` ile bekletilir: bir haberde en az üç farklı satış ifadesi geçmelidir. 31 Ekim 2026'da Bomba32'nin etiketsiz bir mağaza indirimi yerel haber olarak kuyruğa girdi; bu yüzden indirim ve kampanya ifadeleri de listeye eklendi. Bir kurumun tek cümlelik indirim duyurusu bekletilmez.

Kod/yerel test başarısı ile GitHub bulut erişimi farklı kanıtlardır. Kesin güncel kaynak durumu ilgili Actions çalışmasının indirilebilir `research.json` dosyasından alınmalıdır. Özellikle SDÜ SKS yerelde okunabilse de önceki bulut çalışmalarında zaman aşımı vermiştir; sonraki turda gerçek okuma kanıtı olmadan sağlıklı sayılmaz.

Araştırma en fazla 40 içerik kaynağı ve dört ayrı keşif kanalı kabul eder. Her kaynağın ayrıntı sayısı ve toplam iş süresi sınırlıdır. Mevcut GitHub araştırması iki saatlik gündüz/akşam planında çalışır; başlangıç gecikebilir. Yayına hazır veya yayımlanmış kayıt sayısı bu aşamada daima sıfırdır.

## Ajans haberleri (24 Aralık 2026)

Sahip'in sözleri: "İzin aldım dha dan sorun yok. Isparta ve Seferihisar için takip e al bunları", "Evet izin fotoğrafları da kullanmayı kapsıyor", "Diğerlerinden de izin aldım", "Tüm kaynaklardan fotoğraf iznimiz var".

- **DHA** (`dha-isparta`, `https://www.dha.com.tr/isparta-haber/`): DHA'nın Isparta sayfası; Eğirdir gibi ilçe haberleri de bu listede. DHA'nın ilçe etiket sayfaları (`/haberleri/yalvac` aramaya yönlenir, `/haberleri/egirdir` eski ve ulusal haberler) kullanılmaz. Site robots.txt yayımlamıyor (404); izin `access_permission` kaydında. Yayın zamanı sayfanın schema.org `datePublished` alanından okunur, güncelleme zamanı asla.
- **Haberler.com + Sondakika.com** (`haberler-isparta` kaydı ve `sondakika-isparta` üyesi): iki site DHA, İHA ve AA haberlerini ajans adıyla yayımlar; robots.txt okumaya izin verir. Yalnız `articleAuthor` alanında ajans adı olan haberler alınır (`agency_byline_missing`); sitenin kendi derleme yazıları (okul tatili, kesinti listeleri) alınmaz.
- İHA'nın kendi sitesi 403 verir ve robots.txt'si yapay zekâ botlarını engeller; Facebook sayfaları robots.txt ile kapalıdır. İkisi de okunmaz; İHA haberleri Haberler.com/Sondakika.com üzerinden ajans adıyla gelir.

**Fotoğraflar.** Her kaynağın yalnız kendi görsel sunucusu ve haber fotoğrafı yolu açıktır: `image.dha.com.tr/i/dha/…`, `foto.haberler.com/haber/…`, `foto.sondakika.com/(crop/…/)haber/…`. Kart açıklamasında "Fotoğraf: DHA", "Fotoğraf: Haberler.com" veya "Fotoğraf: Sondakika.com" satırı zorunludur; eklenemezse kart `photo_credit_missing` ile bekler. Boyut, kimlik eşleşmesi ve görsel inceleme adımları aynen geçerlidir. Bu izinler robots.txt'yi aşmaz (`ROBOTS_OVERRIDE` yalnız İl Özel İdaresi'dir).

**40 kayıt sınırı.** Sınır değişmedi. Bir kayıt en çok üç `members` üyesi taşıyabilir; her üye kendi kimliği, adresi ve alanlarıyla eskisi gibi okunur.

| Kayıt | Üyeler | Not |
|---|---|---|
| `biletinial-isparta` (müzik) | `biletinial-isparta-sahne` (tiyatro) | Aynı platform; iki liste de 14 oturuma kadar okunmaya devam eder |
| `haberler-isparta` | `sondakika-isparta` | Aynı yayıncı grubu, yeni |

**Aynı haber tek gönderi.** Bir ajans haberi farklı başlıklarla birkaç siteden gelebilir. Bir kopyası yayımlandıysa diğerleri `duplicate_story` ile bekler (`same_story.same_report`): fotoğraf eşleştirmesindeki nadir kelime ölçütüne ek olarak bir metnin kelimelerinin en az %75'i ötekinde bulunmalıdır. 24 Aralık durumundaki 930 Isparta ve 392 Seferihisar haberinde bu eşikte farklı olay çifti çıkmadı. Bu oran, yerel bir sitenin kendi cümleleriyle yazdığı haberi yakalamaz; onu aşağıdaki kural yakalar.

**Başka kaynağın kendi cümleleri (25 Aralık).** Kelime oranı, aynı olayı kendi cümleleriyle anlatan ikinci kaynağı göremez. `same_story.retold` her kelimeyi fabrikanın bütün haber geçmişinde ne kadar nadir geçtiğine göre tartar; isim, rakam ve yer adı ağır, gündelik kelime hafiftir. İki yol vardır: (1) iki metnin ağırlıklı benzerliği en az 0,50 ve aralarında en çok 48 saat; (2) kısa/kesik metinler için en çok 12 saat, ortak kelime ağırlığı en az %40 ve iki başlığın da öteki metinde karşılığı (en az %45, biri en az %60). Farklı kaynak şarttır. Şunlar ayrı kalır: bir günü kutlayan iki ayrı mesaj, farklı tarih veren iki uygulama, farklı büyüklükte iki deprem, bir etkinliğin duyurusu ile 48 saatten sonraki açılışı. 25 Aralık durumunda 72 saat içindeki bütün farklı kaynak çiftleri ölçüldü: Isparta'da 964 haberde 76, Seferihisar'da 405 haberde 43 yeni çift bulundu; başlıkların hepsi, şüpheli çiftlerin metinleri de okundu, iki ayrı olayı birleştiren çift görülmedi. 48 saat içinde farklı olayların en yakını 0,45'tir (korsan taşımacılıkta iki ayrı günün haberi); eşikle arası dardır. Kitap fuarının duyurusu ile açılışı 0,49'dur ve 55 saat arayla ayrı kalır. Bağ en çok bir ara kopya üzerinden ve en çok bir "kendi cümleleri" halkasıyla kurulur. Yayımlanmamış bir haber hiçbir kopyayı bekletmez.

## 30 Aralık 2026 gece denetimi

Bütün kaynaklar canlı okundu ve tutulan her kaydın nedeni incelendi. Kayıtlı 1.046 haberin hiçbirinde "bölüm" kelimesi geçmiyordu.

**Kelime denetimi.** "Ölüm" kelimesi "bölüm" içinde, "öldü" "böldü" içinde, "istifa" "istifade" içinde eşleşmez. "Hücre ölümü", "ürün/kuruyemiş/meslek seçimi" gibi incelenmiş zararsız kalıplar yalnız metinde çıkarılır; başlık her zaman olduğu gibi denetlenir. Resmî tören haberindeki "siyasi parti temsilcileri" ifadesi, metinde kaymakam, garnizon, daire amiri, muhtar, çelenk gibi tören kanıtı varsa siyasi haber sayılmaz. Bilet platformundaki tiyatro, konser ve sinema etkinliğinin konu metni kurgudur; hassas haber gibi tutulmaz.

**Kurum ağzı.** "Hastalarımıza", "öğrencilerimizin", "Valimiz", "Kaymakamımız" gibi iyelikler nötr Türkçeye çevrilir (`editorial_voice.py`). Birinci kişi yüklemi ("düzenledik") haberi yine bekletir. Kısaltılan metin bir alıntının ortasında bitiyorsa açık kalan tırnak alıntı sayılır.

**Yerellik.** SDÜ, ISUBÜ, Süleyman Demirel Üniversitesi, Davraz ve Isparta32Spor tek başına yerellik kanıtıdır; metin başka bir ili anıyorsa sayılmaz. Yayıncının habere kendi verdiği "Isparta" bölüm etiketi de kanıttır, ancak metin başka il veya ulusal konu (Türkiye geneli, bakanlık, katalog) içermiyorsa.

**Tarihsiz duyuru.** Metninde yalnız geçmiş bir etkinlikten söz eden haber duyuru sayılmaz. Başlıkta etkinlik kelimesi, herhangi bir hizmet kelimesi (kesinti, başvuru, ihale, uyarı) veya geleceğe dönük ifade varsa haber eskisi gibi bekler.

**Yeni kaynaklar** (`members`; 40 kayıt sınırı değişmedi): Isparta Manşet, Yalvaç Haber, Yenişarbademli Belediyesi. Üçü de robots.txt'ye uyar (belediyede dosya yok, 404). Fotoğraf: Sahip 30 Aralık'ta bu üç kaynak için "İznim var" dedi (`photo_permission_all`); "Fotoğraf: <kaynak>" satırı zorunludur. Isparta Manşet neredeyse bütün kapaklarına manşetini, logosunu ve takip şeridini basıyor; önce haberin kendi galerisi ve metin içi fotoğrafları okunur (`source_images.GALLERY`). Isparta Manşet ve Yalvaç Haber'de `photo_check: photograph_only` geçerlidir: üzerinde yazı olan görsel kullanılmaz, kart temiz fotoğraf bekler ve aynı görsel 6 saat yeniden indirilmez. `photos_pending_permission` bundan sonra eklenecek izinsiz kaynaklar için kodda durur.

**Bakılıp eklenmeyenler:** Isparta Gündem (son haber Nisan 2026), Isparta Son Haber (Aralık 2023), Eğirdir Haber (yalnız ulusal içerik), Isparta Haber (yanıt yok), Şarkikaraağaç Belediyesi (haber sayfasında tarih yok).

Panelde kaynak başına `latest_published_at` artık doludur: açılan ama haftalardır yeni haber koymayan sayfa ayırt edilir.
