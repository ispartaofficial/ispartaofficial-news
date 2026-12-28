# Kuyruk temizliği ve güvenli tekrar okuma — 13 Aralık 2026

## Süresi geçen bekleyen kartlar

13 Aralık durumunda 519 kart `blocked_source` olarak kalıyordu: kaynak beklemesi
(`reader_verification_held`) `publication_reason` içinde tarih kontrollerinden
önce döndüğü için bu kartlar hiç `expired` olmuyordu. `deadline_reason` yalnız
kesin son tarihlere bakar: haber 48 saat, başlıktaki gün geçti, hizmet
duyurusunun geçerlilik sonu, etkinliğin bitişi. Kaynak beklemesi olsun olmasın,
son tarihi geçen `prepared` / `blocked_source` kart araştırma turunda
`expired` olur. Elle SQL silme yapılmaz; kayıtlar silinmez. Yayınlanmış,
yayında veya belirsiz kartlara dokunulmaz. Son tarih uzatılmaz, gevşetilmez.

13 Aralık kopyasında ilk turda 513 bekleyen kart (459 haber, 54 etkinlik)
`expired` olur; hâlâ süresi içinde olan 4 bekleyen kart ve 3 hazır kart kalır.

## Yayın işinde panelin yeniden okunması

12 Aralık'ta (çalışma 48953656903) yayın işi data.json'u Pages dağıtımından
yaklaşık bir dakika sonra okudu ve önceki paneli aldı; yeni kartın görseli
listede olmadığı için sonuç `media_missing` oldu ve iş başarısız sayıldı.

Yayın işi artık panel, geri yüklenen durumdaki son araştırmadan eskiyse veya
okunamıyorsa 30 sn, sonra 60 sn bekleyip yeniden okur. Bu, hiçbir kart
sahiplenilmeden ve Meta'ya hiçbir istek gitmeden önce olur; çift gönderim
olasılığı yoktur. Panel hâlâ eskiyse sonuç `media_not_deployed` (bekleme)
olarak kaydedilir; iki saat sürerse uyarı verir. Sahiplenme / belirsiz
(`publishing` / `uncertain`) mantığı değişmedi.

## Kayıt geçmişi her işte yeniden indirilmez (28 Aralık 2026)

`automation-state` dalı fabrikanın kayıt dosyasını her yazmada yeni bir kayıtla saklar. `state_git` bu dalı derinlik sınırı olmadan indirdiği için her iş bütün eski kopyaları alıyordu. 28 Aralık'ta Seferihisar'da 9.651 kayıt vardı: okuma 225-295 saniye sürdü, yazma işi 5 dakikalık sınıra takılıp iptal oldu. İptal olan araştırma yayın işini başlatmadığı için 08:30-09:30 yayın aralığı boş geçti. Isparta'da 7.362 kayıtla okuma 80-105 saniyeydi.

- `state_git.remote_head` artık yalnız son kaydı indirir (`--depth=1`); ölçümde 4,5 saniye. Uzaktaki geçmiş silinmez ve büyümeye devam eder.
- Eşzamanlı yazma koruması (`--force-with-lease`) ve kayıt denetimi değişmedi; `tests/test_state_download_size.py` ikisini gerçek bir Git deposuyla sınar.
