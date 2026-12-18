# Masukan: dok/dat/ota_timeline.dat
# Kolom: 1 indeks_perangkat 2 t_mulai_s 3 t_selesai_s 4 kode_keadaan
load "gnuplot/umum.gp"
set output "gbr/ota_timeline.pdf"

set xlabel "Waktu sejak kampanye OTA dimulai (s)"
set ylabel "Perangkat"
set yrange [-0.5:*]
set ytics 1
unset grid
set style fill solid 0.85 border lc rgb "#6E6E6E"

plot "dat/ota_timeline.dat" using (($2+$3)/2):1:(($3-$2)/2):(0.35):4 with boxxyerror lc variable notitle
