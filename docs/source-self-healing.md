# Kaynak okumasının kendini toparlaması — 13 Aralık 2026

Son 100 araştırmada (10–13 Aralık) Valilik okuyucusu 99 kez `reader_failed`
verdi ve hiç uyarı çıkmadı; dört `isparta.edu.tr` sunucusu 11 Aralık 15.14'ten
beri 58 çalışmada birlikte zaman aşımına düştü; AEDAŞ 100 çalışmanın hepsinde
zaman aşımı verdi. Aynı adresler Türkiye'deki bir bağlantıdan 1,3–2 saniyede
açılıyor.

## Yeniden deneme

- Zaman aşımı veya kopan bağlantı bir kez (gözden geçirilmiş kaynakta en çok iki
  kez) tekrar denenir; bekleme 3 sn, sonra 9 sn.
- Tüm çalışma için en fazla 6 tekrar vardır; geniş bir kesinti araştırmayı
  uzatamaz.
- Tekrardan sonra da iki isteği cevapsız kalan sunucuya o çalışmada başka istek
  gönderilmez; diğer kaynaklar beklemeden okunur.
- HTTP reddi (403 vb.), robots ve TLS hatası hiç tekrar edilmez, aşılmaz.
- AEDAŞ için `timeout_retries: 0` korunur.

## Geri çekilme (devre kesici)

Son 6 denemesinde de cevap vermeyen (`source_timeout` / `source_connection_failed`)
kaynak sonraki 3 çalışmada istek almaz (`source_backoff`), dördüncüsünde tekrar
yoklanır (yaklaşık iki saatte bir). Cevap verdiği ilk çalışmada normale döner.
Okunmayan kaynağın önceki kayıtları, başarısız okumadaki gibi "yeniden
görülmedi" beklemesine girer; hiçbir kayıt okunmadan doğrulanmış sayılmaz.

## Aynı sunucuda alternatif liste sayfası

Kaynak, kendi sunucusunda en çok iki gözden geçirilmiş alternatif liste
(`fallback_listings`: yalnız `url`, `link_selector`, `listing_title_selector`,
`listing_date_selector`) tanımlayabilir. Ana liste zaman aşımına düşer, bağlantı
koparsa veya hiç kayıt göstermezse sırayla bunlar okunur. Robots kuralları
aynen geçerlidir. Valilik, Belediye ile aynı yapıya geçti: ana sayfa kartları,
alternatif olarak `/haberler`; bağlantılar artık sayısal değil, ad biçiminde.
Valilik ve `isparta.edu.tr` sitelerinde RSS veya site haritası yoktur (404;
`sksdb.isparta.edu.tr/tr/rss` bir HTML sayfasıdır).

## Panelde uyarı

`unreadable_sources`, en az 48 saattir her çalışmada okunamayan kaynakları
gösterir; daha önce hiç kayıt vermemiş okuyucular da dahildir. Bilinen ve
aşılmayacak engeller (`quiet_acknowledged`) "bilinen engel" olarak işaretlenir.
Onaylanmamış olanlar işletim gözlemcisinde `source_unreadable` uyarısı açar.

## Bilinen bulut engelleri

- **AEDAŞ planlı kesintiler:** Bulut (GitHub Actions) adreslerinden sürekli zaman
  aşımı, yerelden 200. Bu bir bulut IP engelidir; aşılmaz. Devre kesici bu
  kaynağın her çalışmada harcadığı süreyi dörtte bire indirir.
- **İSUBÜ (`sksdb`, `toplumsalkatki`, `etkinlik`, `www.isparta.edu.tr`):** 11
  Aralık'tan beri dört sunucu birlikte buluttan zaman aşımına düşüyor, yerelden
  açılıyor. Büyük olasılıkla kurumun bulut adreslerine uyguladığı bir ağ
  engelidir; aşılmaz. Panel uyarısı açık bırakılır; engel kalkarsa devre kesici
  en geç iki saatte okumayı kendiliğinden geri açar.
