# Kaynağa bağlı görseller — 22 Ekim 2026

## 24 Aralık 2026: İl Özel İdaresi fotoğraf izni, SDÜ ve İl MEB fotoğrafları

Sahip'in ofis sohbetindeki sözü (24 Aralık 2026): "Sdü ve aç Seferihisar adayı için,
Isparta için il özel idareden izin aldım görsellere kullanabilirsin kaynak belirterek.
İl milli eğitim müdürlüğüne de izin aldım orayı da ekleyebilirsin."

**Isparta İl Özel İdaresi.** Kurumun robots.txt dosyası `/kurumlar` yolunu yasaklar;
kendi haber fotoğrafları bu yoldadır. Sahip, kurumdan kaynak belirtilerek kullanım
izni aldığını beyan etti. Bu genel bir robots atlatması değildir; istisna dardır:

- Yalnız `ispartaozelidare` kaynağı, yalnız `www.ispartaozelidare.gov.tr` sunucusu,
  yalnız `/kurumlar/ispartaozelidare.gov.tr/Haber_icerikleri/` altındaki sorgusuz
  `jpg/png/webp` dosyaları (`news_engine/collect.py` `ROBOTS_PHOTO_PERMISSIONS`).
- Yalnız resim okuması; HTML sayfalar, araştırma okuyucusu (`isparta/fetch.py`) ve
  başka her yol/sunucu robots.txt'ye uymaya devam eder. Isparta Belediyesi ve
  kaymakamlıkların aynı `/kurumlar` engeli aynen sürer.
- Kaynak tanımında izin kaydı (`photo_permission`: kimden, kayıt tarihi, kapsam,
  şart, kredi) eksiksiz olmalıdır; kayıt yoksa veya eksikse istisna kapanır.
- Bu fotoğrafla hazırlanan her kartın açıklamasına `Kaynak:` satırının altına
  "Fotoğraf: Isparta İl Özel İdaresi" yazılır. Satır sığmazsa (açıklama sınırı,
  kaynak satırı yok) kart `photo_credit_missing` ile bekletilir; kredisiz yayın
  yapılmaz. Fotoğraf başka bir kaynağın aynı haberine bağış olarak kullanılırsa da
  aynı kredi yazılır.
- Normal tür/boyut, yönlendirme yasağı, makale kimliği (başlık, tarih, adres) ve
  başka haberde kullanım kapıları değişmedi.

**SDÜ haberleri.** Gövde fotoğrafları kendi sunucusunda (`/SDU_Files/Images/`) ve
robots izinlidir. Sayfa yalnız güncelleme gününü yazdığı için fotoğraf kimliği
`photo_identity_date_selector` ile bu günü liste günüyle eşleştirir; haber sonradan
başka bir günde güncellenirse eşleşme bozulur ve fotoğraf kullanılmaz (güvenli
taraf). Bu gün yayım tarihi olarak hiçbir yere yazılmaz. 24 Aralık örneğinde ilk
gövde fotoğrafı 2,2 MB PNG idi; 2 MB okuma sınırı değiştirilmedi, bu yüzden bazı SDÜ
haberleri sınırı aşan dosya nedeniyle fotoğrafsız kalabilir ve fotoğrafsız paylaşım
kuralı gereği yayımlanmaz.

**İl MEB.** Haber fotoğrafları kendi sunucusundaki `meb_iys_dosyalar/` JPEG
dosyalarıdır; robots izinlidir, istisna gerekmez. Mevcut kural geçerlidir: haberin
kendi fotoğrafı için ayrı kredi satırı yazılmaz, kaynak `Kaynak:` satırındadır.

Fotoğrafsız paylaşım yasağı, kapalı yapay zekâ görseli ve kapalı
`ILLUSTRATIONS_ENABLED` ayarı değişmedi.

## 30 Ekim: konusu sınıflandırılmamış güncel haberin kendi fotoğrafı

Kullanıcı kararı: haberin kendi gerçek görseli varsa o kullanılır; yoksa habere
uygun yapay zekâ görseli hazırlanır ([görsel üretimi](image-generation.md)).
Gözden geçirilmiş konu listesi dışındaki güncel haber (`unclassified_news`) artık
`article_photo` konusuyla aynı makale kimliği, başlık, tarih, kanonik adres,
yayınevi CDN yolu, arşiv/temsili/reklam etiketi ve başka haberde kullanım
kapılarından geçer. Konu etiketi olmadığından model yalnız fotoğrafın başlık
grafiği, logo, ekran görüntüsü veya boş kare olmadığını denetler; OCR, iki
segmentasyonda doğrulanan dört veya daha fazla kelime, görüntünün %3'ünü aşan
yazı alanı ya da yıl içeren görseli reddeder. Bomba32/Haber32'nin büyük başlıklı
kolajları bu yüzden kullanılmaz; haber yapay zekâ sahnesine geçer. İleri tarihli
duyurular ve fotoğraf konusu bilerek kapatılmış haberler bu yola girmez.

30 Ekim akşamı kullanıcı önceliği netleştirdi: gerçek fotoğraf varsa mutlaka o.
O gün yapay zekâ sahnesiyle yayımlanan beş haberden dördünün kaynak gövdesinde
gerçek fotoğraf vardı; hiçbiri denenmemişti. Bomba32'nin öne çıkan görseli başlık
kolajıydı (Ethem amca, Yiğit) ve yalnız Haber32 gövde fotoğrafı seçicisine
sahipti. Değişiklik (`isparta/source_images.py`):

- Bomba32 de `.article-text > p > img[src]` gövde fotoğraflarını kolajdan önce
  dener. Başka haberlere bağlantılı küçük resimler bu seçiciye girmez.
- Belediye/kaymakamlık portalları (`official_portal`, `archive_article`) kendi
  gözden geçirilmiş okuyucularıyla yeniden okunur: kurum kimliği, sayfa
  başlığı ve sayfada yazan tarih haberle aynı olmalıdır; gövdedeki görseller
  sırayla denenir. Liste sayfası yeniden okunmaz, bu yüzden tarihi yalnız
  listede olan haber fotoğrafsız kalır.
- Isparta Belediyesi ile kaymakamlık portallarının `robots.txt` dosyası görsellerin
  bulunduğu `/kurumlar` yolunu yasaklar; bu engel aşılmaz, bu kaynaklar yapay zekâ
  sahnesine veya görselsiz bekleyişe kalır. Keçiborlu Belediyesi gibi engelsiz
  portallarda gövde fotoğrafı kullanılır.

30 Ekim durum kopyasıyla kuru deneme (CLIP/OCR hariç, salt okuma): Bomba32
Ethem amca ve Cumhuriyet Bayramı haberlerinde iki gerçek gövde fotoğrafı seçildi
ve boyut kapısından geçti; Keçiborlu, Ajans32 ve Haber32 de fotoğraf verdi. Yiğit
haberinin gövdesinde fotoğraf yok, yalnız başlık kolajı var. Son "haber fotoğrafı
mı, yazı grafiği mi" kararı bulutta CLIP ve OCR ile verilir.

## 25 Ekim: gerçek haber fotoğrafı ve normal 4:3 kaynak çerçevesi

Haber32'nin yalnız `www.haber32.com.tr` kaynağına ait
`haber32comtr.teimg.com/haber32-com-tr/uploads/` resimleri ve aynı yolun
açık boyutlu CDN türevleri gözden geçirildi. Bu tam kaynak/alan/yol eşleşmesi
başka yayınevine, sorgulu adrese veya genel TE CDN alanlarına izin vermez.
Normal robots, TLS, tür/boyut, yönlendirme ve makale kimliği kapıları sürer.

Bu yayınevinin ana görseli çoğu zaman büyük başlık yazılı bir kolajdır.
Yalnız makale metninin doğrudan resim paragraflarındaki doğal orijinaller
önceliklidir; metin içine konan bağlantılı başka haber kartları, reklamlar ve
arşiv/temsili etiketli resimler bu seçime girmez. Aynı makalenin ilk iki
adayı sırayla denetlenebilir. Her aday mevcut turdaki iki resim okuma
bütçesinden yer tüketir; ilk resim yanlış konudaysa ikinci otomatik onay
almaz. Denetleyici kullanılamıyorsa ikinci resimle boşuna devam edilmez.

Gerçek kaynak fotoğraflarında sık kullanılan 2048×1536 / 4:3 çerçeve,
önceki en az 1,4 oran kuralı yüzünden konu denetimine ulaşamıyordu. En az
640 piksel genişlik, dört milyon piksel, dosya/EXIF sınırları korunarak
yatay 1,2–2,6 aralığı desteklenir. Haberlerde dikey/kare/küçük dosyalar
genişletilmedi. Tam kaynak çerçevesi kartta korunur; yüzler veya kaynak
işaretleri keyfi kırpılmaz.

25 Ekim yerel gerçek kaynak kontrolünde Gül 2 Sanayi Kooperatifi genel
kurul haberinin ilk doğal fotoğrafı (dışarıda yürüyen grup) mevcut CLIP
toplantı denetiminde reddedildi. İkinci doğal fotoğraf (masa başındaki
genel kurul heyeti) mevcut üç görünümde 0,24 eşik ve 0,015 fark koşulunu
geçti; trafik/sel/yol yapımı olarak denemeler reddedildi. Model, metin
tanımı veya eşikler değiştirilmedi. Yerel önizleme ve sonraki gerçek bulut
hazırlığı/Meta teslimi farklı kanıtlardır; yerel sonuç paylaşım değildir.

Kamu raporu artık yalnız sınırlı kontrol aşamalarının ret sayısını gösterir
(`source_binding`, `image_format`, `visual_subject` gibi). Ham kaynak veya
model hata metni, adres veya özel bilgi bu teşhise girmez.

## 24 Ekim: aynı haberin gerçek görseline erişim

Kullanıcı Isparta gönderi ve haber story'lerinde mümkün olduğunca doğru, uygun
ve gerçek görsel istedi. Gerçek sayfa yapısında iki somut eksik doğrulandı:
Bomba32'nin ana fotoğrafı metin gövdesinin dışında ve yayınevinin TE CDN
alanında; Ajans32'nin ana görseli metin çocuğunun dışında, `src` yerine
`srcset` kullanıyor. İki yayınevinin yalnız tam kaynak alanı, tam CDN alanı ve
yayınevine özgü resim yolu eşleşmesi kabul edilir. CDN robots kuralları aynı
normal TLS/robots okuyucusuyla uygulanır; yönlendirme veya genel alt alan
izni yoktur. Yeni bir izin veya erişim anahtarı oluşturulmaz.

Kaynak resminin kimliği, genel schema.org tahminine bırakılmaz. Isparta'nın
gözden geçirilmiş makale okuyucusu aynı başlık ve asıl yayım tarihini yeniden
okur. SDÜ/ISUBÜ takvimleri de aynı başlık, başlangıç/bitiş, saat ve mekânla
eşleşen seansın kendi görselini seçer; ortak ISUBÜ yer tutucuları yine reddedilir.
Arşiv/temsili etiketler, farklı tarih veya farklı başlık kabul edilmez.

Cadde/yol yenilemesinin açıkça başladığı haber için ayrı `roadworks` konusu
eklendi; yalnız aynı haberin kaynak fotoğrafında kullanılabilir, üretilecek
bir olay görseli izni değildir. Yerel CLIP ve OCR eşikleri düşürülmedi. Yol
fotoğrafını bulmak, fotoğrafın son onayı değildir: 24 Ekim yerel kontrolde
Ajans32 Cumhuriyet Caddesi fotoğrafı doğru makaleye bağlanabildi ama CLIP
eşik altında kaldı ve kullanılmadı. Bomba32 drone haberi için geniş bir yeni
fotoğraf konusu etkinleştirilmedi. Görsel bulunamayan veya denetimi geçmeyen
haberde bilgi kartı kalır; tüm haberlerin resimle tamamlandığı iddia edilmez.
Bu yerel inceleme doğal bulut teslimi veya Instagram paylaşımı değildir.

Isparta'nın kaynak fotoğrafı/afiş hattı, yeni üretim hizmetinden bağımsızdır.
`SOURCE_PHOTOS_ENABLED=true`, yalnız mevcut güvenilir okuyuculardaki aynı
makale/etkinliğe bağlı görsel adaylarını değerlendirmeye açar.
`ILLUSTRATIONS_ENABLED=false` kalır; Cloudflare veya Meta anahtarı araştırma işine
verilmez. Yeni ücretli servis veya kota artışı yoktur.

Türkçe/İngilizce Tesseract ve sabit revizyon/hash ile denetlenen yerel CLIP CPU
modeli normal araştırma işine kurulur. Model kurulamazsa ya da OCR/konu/tarih
kontrolü başarısızsa resim onaylanmaz, mevcut logolu bilgi kartı korunur.
Model kontrolü kimlik/mekân kanıtı veya doğruluk garantisi değildir.

Mevcut üretim kuralları korunur: en fazla iki resim adayı okuması, robots/TLS ve
güvenilir sunucu sınırı, aynı kaynak adresi/başlık/tarih/mekân/seans bağı, belirsiz
veya başka haberde kullanılmış resmin reddi, afişin tam çerçevesi ve gerçek kart
kırpmaları. Tüm haber türlerinde resim bulunacağı iddia edilmez; geniş ve belirsiz
konularda bilgi kartı devam eder. Bilet platformunun dış CDN resmi sırf görünür
olduğu için güvenilir sayılmaz; mevcut sınırlar gevşetilmemiştir.

Görsel ilk kez bağlanırken önceden hazırlanmış metin kartının görsel incelemesi,
sürümlü dosya yolu ve JPEG özeti birlikte yenilenir. Modeli olmayan yayın işi,
kalıcı olarak doğrulanmış resim bağını kullanır. Başlamış/yayımlanmış/belirsiz
iddiaların eski pikselleri ve metni değiştirilmez. Kaynak yalnız açıklamadadır.

Canlı araştırmada ayrıca görülen TOKİ arsa haberi, gövdesindeki spor tesisleri
sözcüğü yüzünden spor kategorisine düşüyordu. Kategori artık açık başlık
ipuçlarından daraltılır; yan ayrıntı haberi spor veya ulaşım haberi yapamaz.

Testler; metin kartından resimli karta gerçek SQLite/JPEG/manifest geçişini,
üretim kapalıyken kaynak resmini denetlemeyi, sonradan modelsiz aynı resim/proof
bağını korumayı ve eksik model/OCR/yanlış afiş tarihi/yanlış konuda bilgi kartına
dönüşü kapsar. Test görselleri yapay fixture'dır. Gerçek bulut kurulum sonucu,
okunan resim sayısı ve başarılı gerçek resim bağı ayrıca tarihli raporla
doğrulanır; kod ve yeşil iş tek başına bir resmin onaylandığı anlamına gelmez.

Meta uygulaması bu aşamada yalnız oluşturma özetinde hazırlandı. Son düğme Meta
Platform Terms ve Developer Policies kabul ettiği için işlem anında kullanıcı
onayı beklenir. Sosyal yayın, yeni izin/anahtar ve Facebook bağlantısı açılmadı.

## 22 Kasım: dolu önbellek yeni taslakları durduruyordu

Kaynak fotoğraf önbelleği 80 dosyayla sınırlıdır. Yayımlanmış kartların fotoğrafları
hiç boşaltılmadığı için 17 Kasım'da 80 yerin tamamı yayımlanmış kartlarla doldu;
18 Kasım'dan itibaren hiçbir yeni taslak kendi haberinin fotoğrafını bağlayamadı
(`source_photos.deferred`, `downloaded: 0`). Fotoğrafı bağlanamayan haber
"kendi resmi olabilir" diye beklediğinden temsili sahne de denenmedi
(`illustrations.attempts: 0`) ve taslaklar `awaiting_content_visual` ile kaldı.

Artık yer gerektiğinde yalnız iki günden eski yayımlanmış kartların fotoğrafları,
en eskiden başlayarak ve yalnız gerektiği kadar boşaltılır. Taslak, yayın sürecindeki
ve sonucu belirsiz kartların pikselleri hiç boşaltılmaz; iki gün içinde yayımlanmış
kartlarınki de (Facebook aynası ve hikâye kontrolü) korunur. Sınırlar artırılmadı.
Boşaltılan kartın onaylı JPEG özeti kayıtta kaldığından aynı fotoğraf başka bir
habere yine bağlanamaz. Fotoğrafı boşaltılmış eski kart panelde fotoğrafsız
yeniden çizilmez; hiç paylaşılmamış bir görüntü göstermek yerine panelden düşer.
Instagram'daki gönderiye dokunulmaz.
## Tüm kaynaklarda fotoğraf izni (24 Aralık 2026)

Sahip'in sözleri: "Diğerlerinden de izin aldım", "Tüm kaynaklardan fotoğraf iznimiz var", "Tüm mevcut kaynaklar bugün ki ler dahil".

- `config/research-sources.json` içindeki tek `photo_permission_all` kaydı izni (Sahip, 2026-12-24) ve her kaynağın kredi adını (`credits`) tutar. Kayıtta adı olmayan bir kaynak kayıt adıyla anılır; hiçbir kaynağın fotoğrafı kredisiz çıkmaz.
- Bir kaynağın fotoğrafı (kendi haberinden ya da aynı haberin başka kaynaktaki raporundan) kullanılan kartın açıklamasında "Fotoğraf: <kaynak>" satırı zorunludur; eklenemezse kart `photo_credit_missing` ile bekler. Satır kayıtlı fotoğraftan yazılır; yayıncı (görsel çalışma zamanı olmadan) da aynı satırı basar.
- Fotoğraf yine yalnız o kaynağın kendi sayfasından ve incelenmiş görsel sunucusundan gelir. Yeni açılan: Kanal32 (`cdn.webaksiyon.com/uploads/13754/…`; logolar ve başka kiracılar kapalı).
- robots.txt ve 403 engelleri aşılmaz; robots istisnası yalnız İl Özel İdaresi'nin kendi iznidir (`ROBOTS_OVERRIDE`). Boyut, kimlik eşleşmesi, CLIP/OCR, ilçe ve aynı-haber kuralları değişmedi; filigran/logo silinmez; yapay zekâ sahneleri kapalı kalır.
## Kanal32 (24 Aralık 2026)

Sahip: "Evet, düzelt." Kanal32 haberleri artık `/<slug>-<id>` adresinde; okuyucu `https://www.kanal32.com.tr/kategori/gundem` listesinden yalnız bu biçimdeki adresleri alır (kategori, sayfa, yazar, video ve sayfalama bağlantıları alınmaz). Fotoğraf kapsamı makalenin kendi sütunudur. Dosya adında "ekran-alintisi", "ekran-goruntusu" ya da "screenshot" geçen Kanal32 görselleri 12 Kasım "yayıncının kendi fotoğrafı" istisnasından yararlanmaz; ancak normal fotoğraf denetiminden geçerse kapak olur. Diğer kaynaklarda bu istisna değişmedi.