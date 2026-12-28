# Isparta günlük hava durumu story — 24 Ekim 2026

Kullanıcı Isparta için her sabah Türkiye saati 08:00 hedefli hava durumu story ve örnek kart istedi. Bu özellik mevcut Isparta Instagram hesabını ve aynı şifreli bağlantı kapsülünü kullanır. Seferihisar logosu, salyangozu, anahtarı, veritabanı veya yayın kayıtları taşınmaz.

## Veri ve kart

Veri MGM’nin Antalya Bölge günlük tahmin bültenindeki yalnız **Isparta** satırıdır. İlçe veya başka ilin satırı yedek sayılmaz. Bültenin açık başlangıç/bitiş aralığı o gün 08:00’ı kapsamalıdır. Kaynak tarihi ve geçerliliği doğrulanmadan kart hazırlanmış sayılmaz. Eksik en düşük veya en yüksek sıcaklık uydurulmaz; ikisi de eksikse paylaşım engellenir. Eski günün tahmini bugünün kartına çevrilmez.

Kart Isparta’nın mevcut gül logosunu, açık zeminini ve küçük fuşya/mürdüm vurgularını kullanır. Tahmin yazıları ve sıcaklıklar programla yerleştirilir; stok tasarım varlıkları depoda tutulur. Günlük yeni görsel üretimi veya bu sohbetle bağlantı gerekmez. Önizleme “paylaşılmadı” olarak işaretlenir. Stok sahne isparta/assets/weather-background-v1.png içindedir; sürüm değiştirilmeden üzerine yazılmaz. Karttaki büyük sayı anlık ölçüm diye sunulmaz: en yüksek değer varsa “Gündüz en yüksek”, yalnız en düşük değer varsa “Gece en düşük” etiketi kullanılır. Kaynakta bulunmayan gece sıcaklığı gösterilmez. Tam hava açıklaması okunur satırlara sığmazsa hava kartı engellenir; diğer haber dışa aktarımları devam eder.

## Bulut zamanlaması

Normal araştırma 09:00’dan önceki her turunda güncel tahmini yeniler ve kartı Pages’e dağıtır; planlı turlar 06:20, 06:50, 07:20, 07:50 ve 08:20’dir. 07:35 hedefli erken hava işi, yalnız güncel ve dağıtılmış bir kart varsa 08:00’a en fazla 25 dakika bekler. 08:00, 08:17, 08:32 ve 08:47 aynı günlük yola güvenli yedek tetikleyicilerdir. Güvenilir main araştırmasının 07–08 yerel saatinde başlatılmış başarılı tamamlanması da bu yolu tetikleyebilir. GitHub kuyruk gecikmesi nedeniyle tam dakika garantisi yoktur.

Yayın sırasında tahmin aynı gün okunmuş ve MGM’nin yazdığı bitiş saati geçmemiş olmalıdır. Canlı manifest ve gerçek 1080×1920 JPEG’nin SHA-256 değerleri karşılaştırılır. 09:00 ve sonrasında geç telafi yayını yoktur. Zamanı geçmiş veya eski tahmin paylaşılmaz.

Geçerli tahmin korunur (27 Aralık 2026): MGM’den yanıt alınamayan kontrol (`source_timeout`, `source_connection_failed`, `source_http_error`, `source_unavailable`) aynı gün okunmuş ve süresi dolmamış kartı engellemez; kart `prepared` kalır, neden `last_result` alanında görünür. MGM yanıt verip satırı kaldırırsa, okunamaz metin verirse veya bülten 08:00’ı kapsamazsa kart eskisi gibi engellenir; TLS ve robots hataları da engeller. Zaman aşımında aynı turda bir kez daha denenir.

### Yedek hava kaynağı (28 Aralık 2026)

27 ve 28 Aralık sabahlarında mgm.gov.tr iki fabrikanın bulut işlerine yanıt vermedi ve hava story’si iki sayfada da çıkmadı. Artık 06:00’dan sonra MGM’den geçerli kart alınamazsa aynı turda MET Norway Locationforecast (`api.met.no`) okunur (`weather_backup.py`). Bu, anahtarsız, ücretsiz ve herkese açık bir servistir; veri lisansı CC BY 4.0 olduğu için yalnız bu karta küçük “Hava verisi: MET Norway” yazısı eklenir. MGM kartında yazı yoktur.

- MGM her zaman önce denenir; yanıt verirse yedek hiç sorulmaz ve hazır yedek kartın yerini MGM kartı alır.
- Yalnız Isparta’nın kendi noktasının 06:00–18:00 saatleri okunur. En yüksek sıcaklık o saatlerin en yükseğidir; gece değeri yazılmaz.
- 12:00–16:59 saatlerinden biri eksikse, model 24 saatten eskiyse, yer/birim/simge beklenenden farklıysa kart hazırlanmaz.
- Hazır yedek kart aynı sabah değiştirilmez; dağıtılmış görselle kayıt böylece hep aynı kalır. `last_result` MGM’nin nedenini göstermeye devam eder.
- İki kaynak da yanıt vermezse story çıkmaz.
- Elle “Run workflow” önizlemesi yedek kaynağın buluttan okunduğunu da yazar.

## Kalıcı yayın ve izinler

Her yerel günün hava story’si weather_stories tablosunda ayrı tek iddia tutar; haberlerdeki iki gönderi ve eşleşen story sayacını, nöbetçi eczane tablosunu veya Facebook’u kullanmaz. Aynı isparta-production kilidi bütün üretim yazımlarını sıralar. Doğru Isparta hesap kimliği kontrol edilir. İlk Meta yazımından önce kalıcı iddia uzakta saklanır; başlamış (`publishing`) iddia otomatik sıfırlanmaz ve tekrar gönderilmez. Önceki gerçek yayınlar ve medya kayıtları korunur.

### Belirsiz iddianın kendini çözmesi (14 Aralık 2026)

14 Aralık 08:00’de container oluşturma çağrısı hata verdi; iddia `uncertain` kaldı ve saatin sonraki işleri yalnız `awaiting_resolution` dedi, story paylaşılmadı. Artık aynı günün `uncertain` hava iddiası, iddiadan en az 10 dakika sonra 08:xx içindeki bir sonraki hava işinde yalnız GET ile çözülür:

- Container kaydı varsa `GET {container}?fields=status_code` okunur. `PUBLISHED` ise hesabın güncel story listesinde (`GET {hesap}/stories?fields=id,timestamp`) fabrikanın hiçbir tablosunda kayıtlı olmayan ve iddia zamanının −2/+45 dakikası içinde tek bir story varsa iddia o media_id ile `published` olur; yoksa açık kalır ve asla tekrar gönderilmez.
- Container hiç kaydedilmediyse `media_publish` hiç çağrılmamıştır (o çağrı yalnız kaydedilmiş ve uzakta saklanmış bir container’dan sonra yapılır). Container `FINISHED`, `ERROR` veya `EXPIRED` ise de kullanılmamıştır. Bu iki durumda story listesinde aynı pencerede kayıtsız/tarihsiz bir story de yoksa iddia kesin olarak gönderilmemiş sayılır.
- Kesin gönderilmemiş ilk iddia, aynı kart dağıtım ve tazelik kontrolleriyle **en çok bir kez** yeniden gönderilir (`retry_publishing`). Tekrar da belirsiz biterse `retry_uncertain` olur; sonraki çözümde gönderilmediği kanıtlanırsa `not_published` olarak kapanır ve bir daha gönderilmez.
- `IN_PROGRESS`, bilinmeyen durum, okunamayan liste veya pencerede kayıtsız bir story varsa iddia belirsiz kalır; çift paylaşım riski alınmaz. 09:00 ve sonrasında yeniden deneme yoktur.

Meta hatası artık iş günlüğüne yazılır: `meta_api_error` satırında yöntem, kimliksiz uç (`{id}/media` gibi), HTTP durumu ve Meta’nın sayısal `code`/`error_subcode`/`is_transient` alanları bulunur; hata metni, URL ve anahtar yazılmaz. Hava sonucu da hangi aşamada (`container`, `wait`, `media_publish` …) kaldığını gösterir.

isparta.production weather girişi mevcut şifreli anahtar çözme/yenileme yolunu kullanır. Yeni Meta izni veya yeni kalıcı anahtar oluşturulmaz. Sonraki doğal yedek veya araştırma işinde yalnız GET ile kayıtlı story’nin aktif listede varlığı denetlenebilir; bu kontrol yeni paylaşım yapmaz.

Manual “Run workflow” yalnız kaynak ve kart önizlemesidir. Meta anahtarına, üretim veritabanına veya kalıcı durum dalına erişmez; yayın işini tetikleyemez. Hazırlanan örnek, gerçek 08:00 teslimi olarak sunulmaz. İlk doğal teslim zamanı geldiğinde API yanıtı, kalıcı kimlik ve mümkünse doğrudan platform ekranı ayrı kanıtlarla değerlendirilir.
