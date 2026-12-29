# Pillow 13.0.0 için geçici CI kararı

AW Center deposunun bakım sorumlusu, 29.12.2026 tarihinde onaylanan bu kararı takip eder.

[GHSA-rr9w-vmjp-9cg9](https://github.com/advisories/GHSA-rr9w-vmjp-9cg9)
kapsamında, güvenilmeyen görüntüler üzerinde belirli `ImageMath` bölme ve mod
işlemleri süreci durdurabilir. Proje kodunda bu işlemlerin kullanımına
rastlanmadı. Risk, bağımlılığın içinde devam ediyor.

`scripts/check_python_audit.py` yalnızca Pillow 13.0.0 için bu bulguyu
GitHub Actions uyarısı olarak gösterir. Başka bir bulgu, eksik tarama
veya doğrulanamayan PyPI yanıtı işin başarısız olmasına yol açar.

İstisna, `pip-audit` bir düzeltme sürümü bildirdiğinde veya PyPI'daki en
yeni Pillow sürümü bu açıkla listelenmediğinde sona erer. Bu durumda
eski sürüm CI'ı durdurur. Bakım sorumlusu düzeltilmiş sürümü kilitlemeli,
görüntü işleme testlerini çalıştırmalı ve geçici istisnayı kaldırmalıdır.
