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
