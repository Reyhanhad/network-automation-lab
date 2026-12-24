# Network Automation & Drift Detection Lab

Lab lokal tiga router FRRouting (FRR) yang dijalankan oleh Containerlab. Tujuannya mempraktikkan routing OSPF, menyimpan konfigurasi jaringan sebagai kode, lalu menemukan perubahan konfigurasi yang tidak tercatat di Git.

## Mengapa proyek ini dibuat?

Satu perubahan manual pada router bisa memutus rute walaupun file konfigurasi di repo terlihat benar. Lab ini membedakan **desired state** (file `configs/*.conf`) dari **running state** (konfigurasi router yang sedang aktif), lalu memeriksa apakah jaringan masih bekerja.

| Alat | Peran | Alasan dipakai |
| --- | --- | --- |
| Docker | Menjalankan router sebagai container | Lab bisa dibuat dan dibuang tanpa VM tambahan. |
| Containerlab | Membuat router dan kabel virtual dari YAML | Topologi mudah dibaca dan diulang. |
| FRRouting | Menyediakan router dan protokol OSPF | Perilaku routing nyata dalam lab kecil. |
| Python | Memeriksa konfigurasi sumber dan keadaan router aktif | Pemeriksaan bisa diotomasi dan diberi exit code. |
| Git | Mencatat konfigurasi yang diinginkan | Setiap perubahan jaringan bisa ditinjau. |

## Topologi

```text
                r1 (10.255.0.1/32)
               /  \
    10.0.12.0/30    10.0.31.0/30
             /        \
 r2 (10.255.0.2/32)---r3 (10.255.0.3/32)
                  10.0.23.0/30
```

`eth0` adalah jaringan manajemen milik Containerlab; subnetnya dipilih otomatis agar tidak berbenturan dengan network Docker lain. `eth1` dan `eth2` membentuk link data. Alamat `10.255.0.x/32` adalah loopback untuk menguji rute OSPF. Perintah `ip ospf passive` pada loopback membuat alamat itu diumumkan tanpa mencari tetangga OSPF di sana.

## Menjalankan

Prasyarat: Linux x86_64, Docker aktif, dan akses Docker. Skrip memakai binary Containerlab `0.83.0` dari rilis resmi GitHub yang disimpan secara lokal di `.tools/containerlab` (tidak masuk Git), image runner `python:3.11-slim`, serta FRR `10.7.1`. Unduhan pertama memerlukan internet. Containerlab berjalan sebagai container dengan hak `--privileged` untuk membuat link virtual di host.

Untuk checkout baru, clone repo dan masuk ke direktorinya. Jika repo sudah ada, cukup masuk ke direktori repo yang ada.

```bash
git clone https://github.com/Reyhanhad/network-automation-lab.git
cd network-automation-lab
```

Jika `.tools/containerlab` belum ada, unduh dari [rilis resmi v0.83.0](https://github.com/srl-labs/containerlab/releases/tag/v0.83.0) dan ekstrak binary tanpa memasang Containerlab ke sistem:

```bash
mkdir -p .tools
curl -fL -o .tools/containerlab_0.83.0_linux_amd64.tar.gz \
  https://github.com/srl-labs/containerlab/releases/download/v0.83.0/containerlab_0.83.0_Linux_amd64.tar.gz
tar -xzf .tools/containerlab_0.83.0_linux_amd64.tar.gz -C .tools containerlab
```

```bash
bash scripts/lab.sh up
bash scripts/lab.sh inspect
python3 scripts/detect_drift.py
```

Untuk melihat router secara manual:

```bash
docker exec clab-netdrift-r1 vtysh -c 'show ip ospf neighbor'
docker exec clab-netdrift-r1 vtysh -c 'show ip route ospf'
```

Untuk menghapus **hanya** lab ini:

```bash
bash scripts/lab.sh down
```

## Cara memahami drift

File di `configs/` adalah konfigurasi yang disetujui. `detect_drift.py` membaca `show running-config` pada setiap router dan membandingkan alamat interface, router ID, dan network OSPF dengan file tersebut. Skrip juga memeriksa dua tetangga OSPF berstatus Full per router dan ping ke loopback router lain.

| Status | Artinya |
| --- | --- |
| `HEALTHY` | Konfigurasi sesuai, dua tetangga Full, dan semua loopback terjangkau. |
| `DEGRADED` | Konfigurasi sesuai dan loopback masih terjangkau, tetapi jumlah tetangga Full tidak sesuai. Redundansi berkurang. |
| `DRIFT` | Konfigurasi aktif berbeda dari file sumber, tetapi loopback lain masih terjangkau. |
| `OUTAGE` | Setidaknya satu loopback lain tidak terjangkau; detail konfigurasi tetap ditampilkan bila ada drift. |
| `ERROR` | Skrip tidak berhasil membaca router; status jaringan belum dapat disimpulkan. |

Exit code `0` berarti semuanya `HEALTHY`, `1` berarti ada `DEGRADED`, `DRIFT`, atau `OUTAGE`, dan `2` berarti pemeriksaan gagal membaca setidaknya satu router.

### Simpan bukti sebelum memperbaiki drift

Saat lab hidup, simpan `running-config` ketiga router sebelum menjalankan pemulihan:

```bash
python3 scripts/snapshot_configs.py
```

Skrip membaca semua router lebih dulu. Jika satu router tidak bisa dibaca, snapshot tidak dibuat. Hasil disimpan dalam direktori baru `.snapshots/<waktu-UTC>/` sebagai `r1.conf`, `r2.conf`, dan `r3.conf`. Direktori `.snapshots/` diabaikan oleh Git; konfigurasi aktif dapat memuat informasi sensitif, jadi jangan tambahkan hasilnya ke commit. Skrip ini hanya membaca router dan membuat berkas lokal. Ia tidak mengubah konfigurasi FRR.

Contoh saat latihan drift: jalankan `bash scripts/drift_demo.sh inject`, lalu `python3 scripts/snapshot_configs.py` sebelum `reconcile_ospf.py --apply`. Direktori snapshot yang dicetak bisa dipakai untuk melihat pengumuman OSPF yang hilang setelah router dipulihkan.

Untuk membandingkan semua router dari dua snapshot, berikan nama dua direktori yang dicetak oleh perintah snapshot:

```bash
python3 scripts/compare_snapshots.py 20261224T062030.300422Z 20261224T062116.594914Z
```

Pada contoh ini, `r1` dan `r2` ditandai `UNCHANGED`, sementara `r3` ditandai `CHANGED` dan baris `network 10.255.0.3/32 area 0.0.0.0` terlihat hilang. Exit code `0` berarti kedua snapshot identik, `1` berarti ada perbedaan, dan `2` berarti berkas snapshot tidak bisa dibaca. Ganti kedua nama snapshot contoh dengan nama direktori hasil perintah di labmu. Output diff dapat menampilkan isi konfigurasi aktif; simpan secara lokal bila berisi informasi sensitif.

## Pemeriksaan konfigurasi di CI

Workflow GitHub Actions di `.github/workflows/validate.yml` berjalan pada pull request, push ke `main`, dan pemicu manual. Workflow memakai Python dan PyYAML untuk membaca `topology.clab.yml` serta `configs/*.conf`. Ia memastikan setiap router memakai file startup yang tepat, alamat kedua ujung link berada dalam subnet `/30` yang sama, alamat link dan loopback unik, loopback pasif, router ID OSPF unik, serta network OSPF tepat mencakup subnet interface. Workflow hanya meminta izin baca repository.

Jalankan pemeriksaan yang sama secara lokal tanpa menyalakan Docker:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-ci.txt
.venv/bin/python scripts/validate_configs.py
```

CI ini memvalidasi **desired state** di Git. Ia tidak dapat menyimpulkan apakah router yang sedang berjalan memiliki drift, tetangga OSPF Full, atau konektivitas ping; gunakan `python3 scripts/detect_drift.py` saat lab hidup untuk itu.

### Mengusulkan perubahan lewat pull request

Branch `main` menerima perubahan melalui pull request (PR) dengan pemeriksaan `validate` yang lulus. Contohnya, setelah mengubah dokumentasi atau konfigurasi lab:

```bash
git switch main
git pull --ff-only origin main
git switch -c docs/perjelas-panduan
# Edit file yang ingin diubah, lalu lihat perbedaannya.
git diff
git add README.md
git commit -m "Perjelas panduan lab"
git push -u origin docs/perjelas-panduan
gh pr create --base main --head docs/perjelas-panduan --fill
```

`git` menyimpan dan mengirim commit; `gh` adalah GitHub CLI yang membuat PR. Ganti nama branch, file pada `git add`, dan pesan commit sesuai perubahan sebenarnya. Perintah `gh pr create --fill` membutuhkan setidaknya satu commit di branch yang belum ada di `main`; branch kosong tidak bisa dijadikan PR. Setelah pemeriksaan `validate` hijau, PR dapat ditinjau dan digabungkan. Jika pemeriksaan gagal, perbaiki file di branch yang sama, commit, lalu push lagi.

### Latihan: perubahan biaya OSPF dan rollback melalui PR

[PR #5](https://github.com/Reyhanhad/network-automation-lab/pull/5) menambahkan `ip ospf cost 30` di `r1:eth2`, yaitu link langsung dari r1 ke r3. Setelah diterapkan, rute r1 ke loopback r3 berpindah dari `eth2` ke `eth1` melalui r2 (`10.0.12.2`), dengan metric 20. Biaya ini berlaku untuk arah keluar dari r1; r3 masih bisa memilih jalur langsung menuju r1. PR rollback berikutnya menghapus biaya eksplisit itu dari file sumber agar r1 kembali memakai biaya otomatis.

Setelah PR perubahan biaya atau rollback lulus CI dan digabungkan, jalankan dari branch `main` yang sudah diperbarui:

```bash
git switch main
git pull --ff-only origin main
docker exec clab-netdrift-r1 vtysh -c 'show ip route 10.255.0.3/32'
python3 scripts/apply_ospf_cost.py          # pratinjau; belum mengubah router
python3 scripts/apply_ospf_cost.py --apply  # simpan snapshot, lalu ubah biaya di r1
sleep 3
docker exec clab-netdrift-r1 vtysh -c 'show ip route 10.255.0.3/32'
python3 scripts/detect_drift.py
```

Perintah `--apply` menolak perubahan bila ada selisih konfigurasi lain, menyimpan snapshot sebelum menerapkan biaya, dan memeriksa kembali running-config. Ia tidak menjalankan `write memory`; file Git tetap menjadi sumber konfigurasi saat lab dibuat ulang. Dengan biaya 30, r1 memilih `eth1` lewat r2. Setelah rollback ke biaya otomatis, r1 diharapkan memilih `eth2` langsung ke r3 lagi. Ketiga router tetap harus `HEALTHY` pada kedua keadaan.

### Bukti CI menolak konfigurasi yang salah

Pada [PR latihan #1](https://github.com/Reyhanhad/network-automation-lab/pull/1), network OSPF loopback r3 sengaja diganti sementara menjadi `10.255.0.99/32`, padahal alamat `lo` adalah `10.255.0.3/32`. [Run CI pertama](https://github.com/Reyhanhad/network-automation-lab/actions/runs/51520431739) gagal dan menunjukkan kedua alamat yang tidak cocok. Commit berikutnya memulihkan network yang benar; perubahan salah tidak diterapkan ke router lab. Riwayat PR menunjukkan bahwa pemeriksaan PR dapat menolak konfigurasi keliru sebelum perubahan digabungkan ke `main`.

### Latihan: buat drift dan pulihkan

Jalankan dari direktori proyek setelah lab hidup:

```bash
python3 scripts/detect_drift.py           # awal: ketiga router HEALTHY
bash scripts/drift_demo.sh inject         # hapus pengumuman loopback r3 dari running-config
python3 scripts/detect_drift.py           # r3 DRIFT; r1/r2 OUTAGE setelah rute ditarik
bash scripts/drift_demo.sh restore        # pasang kembali pengumumannya
sleep 3                                  # beri waktu OSPF menyebarkan rute kembali
python3 scripts/detect_drift.py           # kembali HEALTHY
```

`inject` menjalankan `no network 10.255.0.3/32 area 0` di proses OSPF router `r3`. File `configs/r3.conf` tidak berubah, sehingga selisih antara file Git dan running-config bisa dideteksi. Dua tetangga OSPF tetap bisa Full karena kabel antarrouter tidak diubah; setelah OSPF menyebarkan perubahan, rute menuju loopback `r3` bisa hilang dari `r1` dan `r2`. `restore` mengembalikan network itu pada running-config. Perubahan latihan ini tidak disimpan dengan `write memory`, dan `enforce-startup-config` membuat deployment baru memakai file sumber. Gunakan latihan ini hanya pada lab.

### Latihan: pulihkan drift dari file sumber

`reconcile_ospf.py` membaca network OSPF yang diinginkan dari `configs/*.conf`, lalu membandingkannya dengan konfigurasi aktif. Jalankan tanpa `--apply` untuk melihat rencana. Skrip hanya menambahkan network OSPF yang hilang; bila ada network tambahan atau perintah lain yang diperiksa lab berbeda, skrip berhenti untuk pemeriksaan manual.

```bash
bash scripts/drift_demo.sh inject
python3 scripts/detect_drift.py
python3 scripts/reconcile_ospf.py --router r3
python3 scripts/reconcile_ospf.py --router r3 --apply
sleep 3
python3 scripts/detect_drift.py
```

Contoh rencana pada `r3` adalah `+ network 10.255.0.3/32 area 0.0.0.0`. Angka area `0` di file dan `0.0.0.0` di output FRR berarti area OSPF yang sama. Penerapan hanya mengubah running-config di router lab, tidak mengubah file sumber dan tidak menjalankan `write memory`.

### Latihan: pengaman saat ada network OSPF tambahan

Tambahkan network dokumentasi `198.51.100.0/24` pada proses OSPF r3. Tidak ada interface lab di subnet ini, jadi latihan ini tidak seharusnya memutus koneksi. Skrip pemulihan akan menampilkan selisih, lalu menolak `--apply` karena menghapus network yang tidak dikenal memerlukan peninjauan manusia.

```bash
bash scripts/drift_demo.sh extra-inject
python3 scripts/detect_drift.py
python3 scripts/reconcile_ospf.py --router r3 --apply  # exit code 1 memang diharapkan
bash scripts/drift_demo.sh extra-restore
python3 scripts/detect_drift.py
```

Saat network tambahan aktif, r3 seharusnya `DRIFT` walaupun ping antarloopback tetap berhasil. Setelah `extra-restore`, semua router seharusnya kembali `HEALTHY`.

### Latihan: pindah ke jalur cadangan

Sebelum gangguan, `r1` mencapai loopback `r3` langsung lewat `eth2` menuju `10.0.31.1`. Matikan interface `eth2` pada `r1` untuk mensimulasikan putusnya link langsung:

```bash
docker exec clab-netdrift-r1 vtysh -c 'show ip route 10.255.0.3/32'
bash scripts/failover_demo.sh down
sleep 3
docker exec clab-netdrift-r1 vtysh -c 'show ip route 10.255.0.3/32'
docker exec clab-netdrift-r1 ping -c 1 -W 2 10.255.0.3
python3 scripts/detect_drift.py
bash scripts/failover_demo.sh restore
sleep 45
docker exec clab-netdrift-r1 vtysh -c 'show ip route 10.255.0.3/32'
python3 scripts/detect_drift.py
```

Saat link langsung putus dan OSPF selesai menghitung ulang, `r1` harus menggunakan `eth1` menuju `r2` (`10.0.12.2`), lalu `r2` meneruskan paket ke `r3`. Ping seharusnya tetap berhasil. `detect_drift.py` akan menunjukkan `DEGRADED` untuk router yang kehilangan tetangga Full; itu gangguan topologi, bukan perubahan konfigurasi FRR. Selalu jalankan `restore` untuk menyalakan link kembali. Setelah `restore`, OSPF dapat memerlukan sekitar 40 detik untuk membentuk adjacency Full dan kembali memilih jalur langsung lewat `eth2`.

Untuk memeriksa next hop dan ping sekaligus, gunakan skrip pemeriksa rute. Saat semua link aktif, r1 harus memakai r3 langsung:

```bash
python3 scripts/verify_route.py --router r1 --destination 10.255.0.3 --next-hop 10.0.31.1 --interface eth2
```

Saat link langsung dimatikan dan OSPF sudah konvergen, jalur cadangan seharusnya melalui r2:

```bash
python3 scripts/verify_route.py --router r1 --destination 10.255.0.3 --next-hop 10.0.12.2 --interface eth1
```

Exit code `0` berarti next hop/interface cocok dan ping berhasil, `1` berarti route atau ping tidak sesuai harapan, dan `2` berarti pemeriksaan tidak dapat dijalankan.

## Batasan

Ini lab lokal. Pemeriksaan konfigurasi hanya mencakup perintah yang berkaitan dengan IP interface, router ID, dan network OSPF; ia belum menjadi pembanding penuh seluruh konfigurasi FRR. Ping hanya membuktikan konektivitas IPv4 antarloopback pada saat pemeriksaan.

Rujukan: [Containerlab FRR kind](https://containerlab.dev/manual/kinds/frr/), [Containerlab container install](https://containerlab.dev/install/), [FRR OSPF](https://docs.frrouting.org/en/latest/ospfd.html).
