# Ölçüm (İstanbul VPS)

status.voxnup.com'daki saatlik görünüm ve yanıt süresi grafikleri bu betikle üretilir.

- `voxstatus.py probe`: systemd zamanlayıcısıyla **dakikada bir** çalışır, `services.json` içindeki servisleri ölçer.
- `voxstatus.py publish`: **10 dakikada bir** saatlik ve günlük özetleri üretir ve bu reponun `data` dalına iter (dal her seferinde tek commit olarak yeniden yazılır).

Kurulum: `/opt/voxstatus` (kullanıcı `voxstatus`), ham kayıtlar `/var/lib/voxstatus/raw`, deploy key `/opt/voxstatus/.ssh`.
