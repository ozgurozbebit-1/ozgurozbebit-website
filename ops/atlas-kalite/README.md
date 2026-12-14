# ATLAS Kalite — WC
Taslak, henüz canlı değil. Hasta kayıtlarına bağlanmaz.

- Kamu formu: /geri-bildirim/wc/ (www.ozgurozbebit.com.tr)
- Sunucu: ayrı Docker servisi ve SQLite volume. Yönetim paneli yalnızca loopback 8784; SSH tüneliyle erişim. Ingest 8783 yalnızca loopback. Mevcut randevu ve hasta servislerini değiştirmeyin.
- Yetkili operatör ayrı güçlü rastgele WC_FEEDBACK_SECRET (en az 32 karakter) ve WC_ADMIN_PASSWORD (en az 20 karakter) değerlerini sunucuda oluşturup güvenli ortam değişkeni olarak tanımlamalı; GitHub'a veya sohbete koymamalı. Docker compose up -d --build. Veritabanı dizini izinlerini doğrulayın.
- Mevcut HTTPS reverse proxy üzerinde **yalnızca POST /ingest** endpointini ayrı bir host/path üzerinden 8783'e yönlendirin. Diğer yolları engelleyin. TLS, gövde sınırı 4 KiB, istek hızı sınırı, erişim loglarında IP/gövde tutulmaması ve saldırı koruması gerekir. Admin portunu dışarı açmayın. Vercel'de WC_FEEDBACK_URL ve WC_FEEDBACK_SECRET tanımlayın. Bu işlem ve dış erişim doğrulanmadan merge/QR baskısı yapmayın.
- Form kişisel bilgi istemez; not alanına yanlışlıkla kişisel veri yazılabilir. KVKK değerlendirmesi, log politikası, yedek silme süresi ve 90 günlük saklama politikası kurum tarafından doğrulanmalı. Veritabanı otomatik silme işlemi saatlik. Yedekler varsa aynı politikaya tabi olmalı.
- Yönetim paneli yerel SSH tüneliyle http://localhost:8784 (kullanıcı admin). Kimlik doğrulaması, HTML kaçışlama, çözüm işaretleme, 90 gün saklama, toplam ve ortalama, son 200 kayıt içerir.
- Vercel Hobby kullanım uygunluğu ve mevcut hesap yetkisi kontrol edilmeli. Telegram entegrasyonu eklenmedi; daha sonra yalnızca yeni öncelikli bildirim olduğu bilgisi gönderilebilir, not veya kimlik bilgisi gönderilmez.
- Kabul testleri: sentetik 6 yanıtla gönderim, aynı UUID ile yeniden gönderim, bozuk giriş 400, yetkisiz 401/403, bağlantı yokken hata mesajı, panelde kayıt ve çözüldü, 90 gün silme, mobil ekran. Gerçek cihazda doğrulanmadan kullanmayın.
