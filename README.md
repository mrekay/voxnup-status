# Voxnup ölçüm verisi

İstanbul sunucusundan dakikada bir alınan ölçümlerin özeti. Bu dal her 10 dakikada yeniden yazılır.

- `status.json`: son ölçüm
- `days.json`: günlük özet (İstanbul günü)
- `hours/<gün>.json`: saatlik özet

Her değer: `[kontrol, hatalı, ortalama ms, p95 ms, en yüksek ms]`. Kontrol dakikada bir yapılır; hatalı kontrol sayısı kesinti dakikasıdır.
