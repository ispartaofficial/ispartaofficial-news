# Ofis kuyruğu: onaylı haber dışı gönderiler

Sahip kararı (8 Aralık 2026): @ispartaofficial Meta Business Suite'e bağlı
olmadığı için ofisin hazırladığı, kalite kontrolden geçmiş ve Sahip'in
onayladığı haber dışı içerikler (carousel veya tek görsel) bu fabrikanın resmî
Instagram Graph API yayın yolundan, planlı saatte paylaşılır. Kod:
`news_engine/office_queue.py`.

Sahip kararı (14 Aralık 2026): Kuyruk onaylı **story** de taşır (`"kind":
"story"`), örneğin Sahip'in her Perşembe verdiği Cinema Pink İyaşPark haftalık
programından hazırlanan Cuma ve Salı "Bugün sinemada" kareleri. Ayrıntı:
aşağıdaki [Story kayıtları](#story-kayıtları) bölümü.

## Kuyruk kaydı

Her içerik `news_engine/assets/office-queue/ofis-<ofis içerik no>/` klasörüdür:

- `01.jpg`, `02.jpg` … — slaytlar; hepsi aynı ölçüde, 1080x1350 veya 1080x1080
  RGB JPEG, en fazla 10 slayt. Pages'e bayt bayt kopyalanır, yeniden kodlanmaz.
- `caption.txt` — açıklama, UTF-8, LF satır sonu. Birebir gönderilir; fabrika
  editoryal yeniden yazımı, kaynak/fotoğraf notu veya AI notu eklenmez.
- `meta.json`:

```json
{
  "version": "office-queue-v1",
  "office_content_id": 20,
  "kind": "carousel",
  "scheduled_local": "2026-12-11T12:30",
  "timezone": "Europe/Istanbul",
  "slides": ["01.jpg", "02.jpg"],
  "caption_sha256": "<caption.txt SHA-256>",
  "slide_sha256": {"01.jpg": "<SHA-256>", "02.jpg": "<SHA-256>"},
  "credit": "Fotoğraf ve kaynak kredisi",
  "sources": ["https://..."],
  "approval": {"by": "Sahip", "words": "<Sahip'in kendi sözleri>", "date": "2026-12-08"},
  "ai_generated": false,
  "title": "İsteğe bağlı panel başlığı"
}
```

`kind` tek slaytta `single`, 2–10 slaytta `carousel` olmalıdır. Planlı saat
07:00–22:59 arasında olmalıdır. `ai_generated: true` yalnız gönderide üretilmiş
görsel varsa verilir; Instagram'ın AI bilgisi etiketini ekler.

## Kurallar

- **Onay:** `approval` alanı yoksa, `by` "Sahip" değilse, söz veya tarih boşsa ya
  da onay tarihi planlı günden sonraysa kayıt yayınlanmaz (`approval_missing`).
  Eksik/yanlış meta (`meta_incomplete`, `kind_mismatch`, `schedule_invalid`) ve
  SHA-256 ile tutmayan dosya (`file_mismatch`) da yayınlanmaz.
- **Güvenlik denetimleri:** ≤2200 karakter (`caption_too_long`), ≤30 hashtag
  (`too_many_hashtags`), ≤10 slayt (`too_many_slides`), ölçü/oran
  (`slide_size_invalid`, `slide_not_jpeg`), özel cep telefonu numarası yok
  (`private_phone_number`), araştırma kapısının satış dili kuralı
  (`promotional_copy_requires_review`). Tutmayan kayıt panelde
  (`data.json` → `office_queue.entries[].reason`) nedeniyle `rejected` görünür.
- **Zaman:** Planlı saatten önce yayın yok. Saat geçtiyse sonraki çalışmada
  gider; 23:00'ten sonra gece yayını yok, ertesi gün 09:00'dan sonraki ilk
  çalışmaya kalır. Günde en fazla bir ofis gönderisi; şehir köşesi gönderisinin
  paylaşıldığı (veya belirsiz kaldığı) çalışmada ofis gönderisi bekler.
  Gecikmiş kayıtlar sırayla, günde bir tane gider.
- **Tekrar yok:** Talep `office_posts` tablosuna yazılır ve Meta'ya ilk
  çağrıdan önce durum dalına kaydedilir. Paylaşılan kayıt tekrar gönderilmez.
  Belirsiz (`uncertain`) teslim asla yeniden gönderilmez ve çözülene kadar ofis
  kuyruğunu durdurur.
- **Pages doğrulaması:** Yayın işi Pages'teki `data.json` kaydını, slayt
  hash'lerini ve açıklamayı depodaki kayıtla karşılaştırır; tutmazsa
  `media_not_deployed` döner ve talep oluşturmaz.
- **Kalıcı bağlantı:** Yayından sonra `permalink` okunur, `office_posts`
  tablosuna yazılır ve sonraki araştırma çalışmasında panelde
  (`office_queue.entries[].permalink`) görünür. Okunamazsa sonraki yayın işi
  yalnız GET ile tamamlar.

## Story kayıtları

Story bir gönderi değildir; aynı klasör yapısını kullanır ama:

- `01.jpg` … `06.jpg` — 1–6 kare, her biri **1080x1920 RGB JPEG** (≤8 MB).
  Fazlası `too_many_slides`, başka ölçü `slide_size_invalid`, JPEG/RGB
  değilse `slide_not_jpeg`. Pages'e `media/<id>/story-<n>.jpg` olarak bayt
  bayt kopyalanır.
- `caption.txt` **yoktur** ve `meta.json`'da `caption_sha256` bulunmaz
  (story'de metin görselin içindedir; ikisinden biri varsa `kind_mismatch`).
- `meta.json`:

```json
{
  "version": "office-queue-v1",
  "office_content_id": 31,
  "kind": "story",
  "scheduled_local": "2026-12-18T11:00",
  "timezone": "Europe/Istanbul",
  "slides": ["01.jpg", "02.jpg"],
  "slide_sha256": {"01.jpg": "<SHA-256>", "02.jpg": "<SHA-256>"},
  "credit": "Kaynak: Cinema Pink İyaşPark haftalık programı",
  "sources": ["https://..."],
  "approval": {"by": "Sahip", "words": "<Sahip'in kendi sözleri>", "date": "2026-12-17"},
  "ai_generated": false,
  "title": "İsteğe bağlı panel başlığı",
  "alt_text": {"01.jpg": "İsteğe bağlı kare açıklaması"},
  "note": "İsteğe bağlı not"
}
```

- **Onay ve SHA-256:** gönderilerle aynı (`approval_missing`, `file_mismatch`,
  `meta_incomplete`).
- **Metin denetimi:** Açıklama olmadığı için açıklama kuralları (uzunluk,
  hashtag) uygulanmaz; `credit`, `title`, `note` ve `alt_text` metinleri
  birlikte denetlenir: özel cep numarası (`private_phone_number`), kimlik
  bilgisi benzeri metin (`credential_like_text`), satış dili
  (`promotional_copy_requires_review`), satır sonu/uzunluk
  (`meta_text_invalid`, alan başına ≤1000 karakter).
- **Zaman:** Planlı saat **09:00–13:59** arasında olmalıdır
  (`schedule_invalid`). Planlı saatten önce yayın yok (`not_due`). Kaçarsa
  aynı gün **14:00'e kadar** telafi edilir; sonra `expired` olur ve
  atlanır — story o günün bilgisini taşıdığı için ertesi güne kaymaz.
  23:00–09:00 arasında hiç story yok.
- **Gün sınırı:** Günde en fazla **bir ofis story'si**; ofis gönderisi
  sınırından ve şehir köşesinden bağımsızdır (aynı çalışmada ofis gönderisinden
  sonra sırayla gönderilir).
- **Hava/eczane story'si ile çakışma yok:** Hava story'si yalnız 08:00
  saatinde, eczane 17:00'de yayınlanır; ofis story penceresi bunlarla
  kesişmez. Ayrıca bir hava/eczane story'si `publishing` durumundaysa veya
  son 10 dakikada gönderildiyse ofis story'si bekler (`story_spacing`). Tüm
  yayın işleri `isparta-production` eşzamanlılık grubunda sırayla çalışır.
- **Yayın:** Hava/eczane story'lerinin kullandığı adaptör
  (`Instagram.container(..., story=True)` → `media_type=STORIES`), kareler
  sırayla. Talep `office_stories` tablosuna (`container_ids`, `media_ids`)
  Meta'ya ilk çağrıdan önce yazılır; her kareden sonra kaydedilir. Yayınlanan
  kare asla yeniden gönderilmez; yarıda kalan story `uncertain` olur ve
  (gönderilerdeki gibi) çözülene kadar tüm ofis kuyruğunu durdurur.
- **Panel:** `data.json` → `office_queue.entries[]` içinde `kind: "story"`,
  durum (`planned`/`expired`/`publishing`/`published`/`uncertain`/`rejected`)
  ve yayın sonrası `media_ids` görünür. Story'ler için kalıcı bağlantı
  (permalink) okunmaz; ofis kaydına `media_ids` ve yayın saati yazılır.
- **Kapılar:** `config/runtime.json` → `office_queue_enabled` **ve**
  `office_story_enabled`; GitHub yayın değişkenleri
  (`INSTAGRAM_PUBLISH_ENABLED`, `META_TESTS_COMPLETED`) haberlerle aynı.

Ofiste kareler ve paket `araclar/sinema_story.py` ile hazırlanır; paket onay
alanı yalnız Sahip'in sözleriyle doldurulur, onaysız paket üretilmez.

## Kullanım (ofis)

1. Onaylı içeriğin slaytlarını, açıklamasını ve `meta.json`'u yeni bir
   `ofis-<no>` klasörüne koyun; SHA-256 değerlerini hesaplayın.
2. `python -m pytest -q tests/test_office_queue.py tests/test_office_story.py
   tests/test_office_queue_content.py` çalıştırın; gerçek kuyruk testi her
   kaydın geçerli olduğunu denetler.
3. PR açın; Sahip'in o PR için "evet"inden sonra birleştirin.
4. Yayın sonrası panelde `permalink` görünür; ofiste
   `ofis.py ilerlet <id> --url <permalink>` ile kaydedin.

Yayın, `Research and prepare Isparta content` iş akışının `publish` işinde
(07:20–23:50 arası saatte iki kez) haber ve şehir köşesinden sonra çalışır;
yayın kapıları (`config/runtime.json` → `office_queue_enabled`, GitHub yayın
değişkenleri) haberlerle aynıdır.
