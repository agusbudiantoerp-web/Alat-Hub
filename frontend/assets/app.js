const app=document.getElementById('app');document.getElementById('year').textContent=new Date().getFullYear();
const products=[
{title:'Excavator Caterpillar 320D',cat:'Alat Berat',type:'Jual',brand:'Caterpillar',year:2019,loc:'Jakarta, DKI Jakarta',coords:[-6.2088,106.8456],price:'Rp 1.250.000.000',meta:'8.000 jam kerja',img:'https://images.unsplash.com/photo-1579412690850-bd41cd0af397?auto=format&fit=crop&w=900&q=85',tag:'Pilihan',description:"Unit excavator Caterpillar 320D untuk pekerjaan penggalian dan pemindahan material. Informasi contoh: tahun 2019, jam kerja sekitar 8.000 jam, lokasi Jakarta. Buyer dapat meminta konfirmasi kondisi unit, inspeksi, dokumen, dan harga final kepada supplier."},
{title:'Dump Truck Hino 500 FM',cat:'Alat Berat',type:'Jual',brand:'Hino',year:2018,loc:'Surabaya, Jawa Timur',coords:[-7.2575,112.7521],price:'Rp 850.000.000',meta:'120.000 km',img:'https://images.unsplash.com/photo-1519003722824-194d4455a60c?auto=format&fit=crop&w=900&q=85',tag:'Terlaris',description:"Dump truck Hino 500 FM untuk kebutuhan angkutan material proyek dan operasional tambang. Informasi contoh: tahun 2018, odometer sekitar 120.000 km, lokasi Surabaya. Detail kondisi mesin, bak, ban, STNK, dan jadwal inspeksi perlu dikonfirmasi."},
{title:'Wheel Loader Komatsu WA470',cat:'Alat Berat',type:'Rental',brand:'Komatsu',year:2020,loc:'Balikpapan, Kalimantan Timur',coords:[-1.2379,116.8529],price:'Rp 4.500.000',meta:'5.200 jam · per hari',img:'https://images.unsplash.com/photo-1504307651254-35680f356dfd?auto=format&fit=crop&w=900&q=85',tag:'Rental',description:"Unit wheel loader Komatsu WA470 untuk loading dan handling material. Informasi contoh: tahun 2020, jam kerja sekitar 5.200 jam, lokasi Balikpapan. Harga yang ditampilkan merupakan contoh tarif rental harian; ketersediaan operator, BBM, mobilisasi, dan minimum sewa perlu dikonfirmasi."},
{title:'Spare Part Engine Cummins',cat:'Spare Part',type:'Jual',brand:'Cummins',year:2024,loc:'Jakarta Utara, DKI Jakarta',coords:[-6.1384,106.8635],price:'Rp 125.000.000',meta:'Original · Ready stock',img:'https://images.unsplash.com/photo-1581092160562-40aa08e78837?auto=format&fit=crop&w=900&q=85',tag:'Original',description:"Contoh listing suku cadang engine Cummins. Nomor part contoh: 3970944. Keaslian: Original. Persamaan / substitusi: 3970945. Buyer wajib mencocokkan nomor part, tipe mesin, serial number unit, kondisi barang, garansi, dan stok sebelum pemesanan."},
{title:'Batu Bara GAR 4.200',cat:'Komoditas',type:'Jual',brand:'Komoditas',year:2026,loc:'Kutai Kartanegara, Kalimantan Timur',coords:[-0.4422,116.987],price:'Penawaran proyek',meta:'Bulk supply · kontrak',img:'https://images.unsplash.com/photo-1516937941344-00b4e0337589?auto=format&fit=crop&w=900&q=85',tag:'Komoditas',description:"Contoh penawaran pasokan batubara dengan spesifikasi GAR 4.200. Detail kuantitas, toleransi kualitas, hasil analisis laboratorium, lokasi stockpile, skema pengiriman, jadwal lifting, dan syarat pembayaran harus disepakati dalam penawaran resmi."},
{title:'Beras Premium',cat:'Komoditas',type:'Jual',brand:'Pertanian',year:2026,loc:'Makassar, Sulawesi Selatan',coords:[-5.1477,119.4327],price:'Rp 13.500 / kg',meta:'Pasokan rutin',img:'https://images.unsplash.com/photo-1586201375761-83865001e31c?auto=format&fit=crop&w=900&q=85',tag:'Pertanian',description:"Contoh listing beras premium untuk kebutuhan pasokan bisnis dan distribusi. Buyer dapat meminta detail varietas, kadar air, tingkat pecahan, kemasan, kapasitas pasokan per bulan, lokasi gudang, dan jadwal pengiriman."},
{title:'Sewa Dump Truck 10 Roda',cat:'Rental',type:'Rental',brand:'Hino',year:2022,loc:'Samarinda, Kalimantan Timur',coords:[-0.5022,117.1537],price:'Rp 2.800.000',meta:'Per unit / hari',img:'https://images.unsplash.com/photo-1519003722824-194d4455a60c?auto=format&fit=crop&w=900&q=85',tag:'Rental',description:"Contoh layanan sewa dump truck 10 roda untuk proyek dan angkutan material di area Samarinda. Tarif contoh per unit per hari. Kapasitas muatan, kondisi armada, operator, BBM, minimum durasi, mobilisasi, dan area layanan perlu dikonfirmasi."},
{title:'Jasa Hauling & Overburden',cat:'Jasa Bisnis',type:'Jasa',brand:'Jasa',year:2026,loc:'Bontang, Kalimantan Timur',coords:[0.1333,117.5],price:'Sesuai ruang lingkup',meta:'Armada dan operator',img:'https://images.unsplash.com/photo-1504307651254-35680f356dfd?auto=format&fit=crop&w=900&q=85',tag:'Jasa'}
];
let userPosition=null;
const categories=[['⚙','Alat Berat','Excavator, bulldozer, wheel loader','equipment'],['🔩','Spare Part','Komponen dan suku cadang','parts'],['🚚','Rental & Armada','Sewa alat dan kendaraan','rental'],['🌾','Komoditas','Batubara, hasil tani, material','commodities'],['🏗','Jasa Bisnis','Konstruksi, hauling, engineering','services']];
const catKey={equipment:'Alat Berat',parts:'Spare Part',rental:'Rental',commodities:'Komoditas',services:'Jasa Bisnis'};

function distanceKm(a,b){const rad=x=>x*Math.PI/180, dLat=rad(b[0]-a[0]),dLon=rad(b[1]-a[1]),lat1=rad(a[0]),lat2=rad(b[0]);const h=Math.sin(dLat/2)**2+Math.cos(lat1)*Math.cos(lat2)*Math.sin(dLon/2)**2;return 6371*2*Math.atan2(Math.sqrt(h),Math.sqrt(1-h))}
function locateUser(onSuccess){if(!navigator.geolocation){alert('Browser ini tidak mendukung akses lokasi.');return}navigator.geolocation.getCurrentPosition(pos=>{userPosition=[pos.coords.latitude,pos.coords.longitude];onSuccess()},()=>alert('Lokasi tidak dapat diakses. Aktifkan izin lokasi pada browser dan coba kembali.'),{enableHighAccuracy:true,timeout:12000,maximumAge:60000})}
function sparePartMetadata(description){
  const parts=String(description||'').split(/[|\n]/).map(x=>x.trim());
  const get=label=>{
    const entry=parts.find(x=>x.toLowerCase().startsWith(label.toLowerCase()+':'));
    return entry?entry.slice(label.length+1).trim():'';
  };
  return {partNumber:get('Part Number'),authenticity:get('Keaslian'),equivalent:get('Persamaan / substitusi')};
}
function productCard(p){
  const fallback='https://images.unsplash.com/photo-1504307651254-35680f356dfd?auto=format&fit=crop&w=900&q=80';
  const candidates=[...(Array.isArray(p.images)?p.images:[]),p.img].filter(Boolean);
  const image=candidates.find(value=>{try{const u=new URL(value,location.href);return u.protocol==='https:'&&/\.(?:jpe?g|png|webp|gif|avif)(?:$|[?#])/i.test(u.pathname+u.search)}catch(_){return false}})||fallback;
  return '<article class="product"><div class="product-photo" style="background-image:url(&quot;'+ahEscape(image)+'&quot;)"><span class="tag">'+ahEscape(p.tag)+'</span></div><div class="product-body"><h3>'+ahEscape(p.title)+'</h3><div class="meta"><span>⌖ '+ahEscape(p.loc)+'</span><span>'+ahEscape(p.brand)+' · '+ahEscape(p.year)+' · '+ahEscape(p.meta)+'</span></div><div class="price">'+ahEscape(p.price)+' <small>'+(p.type==='Rental'?'/ hari':'')+'</small></div><div class="product-foot"><span class="verified">✓ Supplier terdaftar</span><a class="quote-link" href="#login">Minta penawaran →</a></div></div></article>';
}
function hero(){return '<section class="hero"><div class="container hero-inner"><div class="hero-copy"><div class="eyebrow">B2B PROCUREMENT & BUSINESS MARKETPLACE</div><h1>Temukan mitra pengadaan <span>yang tepat.</span></h1><p>Marketplace B2B untuk alat berat, spare part, rental armada, komoditas, dan jasa bisnis. Cari supplier, bandingkan penawaran, dan kelola kebutuhan usaha dalam satu platform.</p><div class="hero-ctas"><a class="btn btn-primary" href="#equipment">Jelajahi Marketplace →</a><a class="btn btn-outline" href="#register">Daftar sebagai Supplier</a></div><div class="hero-stats"><div><strong>5 Kategori</strong><span>Kebutuhan bisnis</span></div><div><strong>Nasional</strong><span>Jaringan supplier</span></div><div><strong>Terstruktur</strong><span>Proses pengadaan</span></div></div></div></div></section><div class="container search-shell"><form class="search-panel" id="heroSearch"><div class="field"><label>KATA KUNCI</label><input name="q" placeholder="Cari excavator, spare part, beras..."></div><div class="field"><label>LOKASI SUPPLIER</label><select name="loc"><option value="">Semua lokasi</option><option>Lokasi terdekat</option><option>Jakarta</option><option>Kalimantan Timur</option><option>Jawa Timur</option><option>Sulawesi Selatan</option></select></div><div class="field"><label>KATEGORI</label><select name="cat" id="heroCategory"><option value="">Semua kategori</option>'+categories.map(c=>'<option>'+c[1]+'</option>').join('')+'</select></div><div class="field"><label>MEREK / JENIS</label><select name="brand" id="heroBrand"><option value="">Semua</option>'+[...new Set(Object.values(catalogConfig).flatMap(cfg=>cfg.brandOptions))].map(x=>'<option>'+ahEscape(x)+'</option>').join('')+'</select><input name="brandCustom" placeholder="Atau ketik sendiri..." style="margin-top:7px"></div><div class="field"><label>MODEL / SPESIFIKASI</label><select name="model" id="heroModel"><option value="">Semua</option>'+[...new Set(Object.values(catalogConfig).flatMap(cfg=>cfg.modelOptions))].map(x=>'<option>'+ahEscape(x)+'</option>').join('')+'</select><input name="modelCustom" placeholder="Atau ketik sendiri..." style="margin-top:7px"></div><div class="field"><label>TAHUN</label><select name="year"><option value="">Semua tahun</option><option>2024</option><option>2022</option><option>2020</option><option>2019</option><option>2018</option></select></div><div class="field"><label>JENIS</label><select name="type"><option value="">Semua jenis</option><option>Jual</option><option>Rental</option><option>Jasa</option></select></div><button class="btn btn-primary">Cari</button></form></div><section class="section"><div class="container"><div class="section-head"><div><div class="section-kicker">JELAJAHI KATEGORI</div><h2>Seluruh kebutuhan bisnis, satu marketplace</h2><p>Temukan produk dan mitra usaha dari berbagai sektor.</p></div></div><div class="category-grid">'+categories.map(c=>'<a class="category" href="#'+c[3]+'"><div class="category-icon">'+c[0]+'</div><h3>'+c[1]+'</h3><p>'+c[2]+'</p></a>').join('')+'</div></div></section><section class="section"><div class="container"><div class="section-head"><div><div class="section-kicker">PROSES PENGADAAN</div><h2>Dari kebutuhan hingga transaksi</h2><p>Alur pengadaan yang transparan dan terdokumentasi.</p></div></div><div class="steps">'+[['01','Buat kebutuhan','Buyer membuat permintaan penawaran (RFQ) beserta spesifikasi.'],['02','Terima penawaran','Supplier mengirim harga, ketersediaan, dan estimasi.'],['03','Bandingkan & pilih','Buyer membandingkan penawaran dan memilih mitra.'],['04','Pantau transaksi','Kelola PO, pembayaran, pengiriman, dan dokumen.']].map(s=>'<div class="step"><b>'+s[0]+'</b><h3>'+s[1]+'</h3><p>'+s[2]+'</p></div>').join('')+'</div><div class="trust-band" style="margin-top:34px"><div><h2>Kembangkan bisnis bersama AlatHub</h2><p>Perluas jaringan supplier dan temukan peluang pengadaan baru.</p></div><a class="btn btn-primary" href="#register">Bergabung Sekarang →</a></div></div></section>'}
const catalogConfig={
  equipment:{title:'Marketplace Alat Berat',intro:'Temukan excavator, bulldozer, wheel loader, dump truck, crane, dan unit operasional dari supplier.',keyword:'Nama unit / model',placeholder:'Contoh: Excavator CAT 320D',detailLabel:'JENIS UNIT / SPESIFIKASI',detailPlaceholder:'Contoh: excavator, 20 ton, long arm',brandOptions:['Komatsu','Caterpillar','CAT','Kobelco','Hitachi','Volvo','Hino','Dongfeng','Shacman','SANY','Zoomlion','Liebherr','XCMG','Doosan','Hyundai','JCB','John Deere','LiuGong','SDLG','Tonly','HOWO','Isuzu','Mitsubishi Fuso','Scania','Mercedes-Benz'],modelOptions:['Excavator','Bulldozer','Wheel Loader','Motor Grader','Dump Truck','Articulated Dump Truck','Crane','Forklift','Compactor / Roller','Backhoe Loader','Crawler Dozer','Reach Stacker','Mining Truck'],year:true,type:true},
  parts:{title:'Spare Part & Komponen',intro:'Cari suku cadang berdasarkan nama komponen, merek, dan kecocokan dengan unit alat berat.',keyword:'Nama spare part / nomor komponen',placeholder:'Contoh: hydraulic pump, filter, engine',detailLabel:'JENIS KOMPONEN / KOMPATIBILITAS',detailPlaceholder:'Contoh: hydraulic pump, CAT 320D, part number',brandOptions:['Komatsu','Caterpillar','CAT','Kobelco','Hitachi','Volvo','Hino','Dongfeng','Shacman','SANY','Zoomlion','Liebherr','Cummins','Perkins','Deutz','Isuzu','Mitsubishi','Bosch','Fleetguard','Donaldson','Parker','ZF','Allison'],modelOptions:['Engine','Hydraulic Pump','Hydraulic Cylinder','Filter','Undercarriage','Track Shoe','Final Drive','Swing Motor','Transmission','Brake System','Electrical / Sensor','Bucket & Tooth','Tire','Radiator','Seal & Bearing'],year:false,type:false},
  rental:{title:'Rental Alat Berat & Armada',intro:'Bandingkan ketersediaan unit rental, kapasitas, area layanan, dan skema sewa.',keyword:'Unit / kapasitas rental',placeholder:'Contoh: dump truck 10 roda, excavator 20 ton',detailLabel:'JENIS UNIT / KAPASITAS / DURASI',detailPlaceholder:'Contoh: excavator 20 ton, harian, bulanan',brandOptions:['Komatsu','Caterpillar','CAT','Kobelco','Hitachi','Volvo','Hino','Dongfeng','Shacman','SANY','Zoomlion','Liebherr','XCMG','Doosan','Hyundai','JCB','John Deere','LiuGong','SDLG','Tonly','HOWO','Isuzu','Mitsubishi Fuso','Scania','Mercedes-Benz'],modelOptions:['Excavator','Bulldozer','Wheel Loader','Dump Truck','Articulated Dump Truck','Motor Grader','Crane','Compactor / Roller','Forklift','Lowbed','Tronton','Trailer','Bus','Pickup','Water Truck'],year:true,type:false},
  commodities:{title:'Komoditas & Material',intro:'Temukan pemasok batubara, hasil pertanian, material konstruksi, dan kebutuhan pasokan dalam volume bisnis.',keyword:'Nama komoditas / material',placeholder:'Contoh: batubara GAR 4200, beras premium',detailLabel:'JENIS / GRADE / KUALITAS',detailPlaceholder:'Contoh: GAR 4200, premium, 5.000 ton',brandOptions:['Batubara','Beras','Jagung','Gabah','CPO / Minyak Sawit','Kernel Sawit','Gula','Pupuk','Pasir','Batu Split','Semen','Besi Beton','Agregat','Nikel','Bijih Besi','Kayu'],modelOptions:['GAR 4200','GAR 5000','GAR 5500','GAR 6000','Premium','Medium','Pulen','Pipil Kering','Moisture 14%','Curah','Kemasan','Bulk Supply'],year:false,type:false},
  services:{title:'Jasa Bisnis & Operasional',intro:'Temukan mitra jasa hauling, konstruksi, engineering, operator, transportasi, dan layanan pendukung proyek.',keyword:'Nama jasa / ruang lingkup',placeholder:'Contoh: hauling, overburden, engineering',detailLabel:'JENIS JASA / SPESIALISASI',detailPlaceholder:'Contoh: overburden, Kalimantan Timur',brandOptions:['Hauling','Overburden Removal','Coal Getting','Land Clearing','Civil Construction','Road Maintenance','Engineering','Equipment Maintenance','Manpower Supply','Transportasi','Logistik','Survey & Mapping','Drilling','Dewatering','Crushing','Plant Hire','Konsultan'],modelOptions:['Kontrak','Per jam','Per ritase','Per BCM','Per ton','Harian','Bulanan','Project Based'],year:false,type:false}
};
function catalog(key){
  const cfg=catalogConfig[key],cat=catKey[key],list=products.filter(p=>p.cat===cat);
  const options=items=>'<option value="">Semua</option>'+items.map(x=>'<option value="'+x+'">'+x+'</option>').join('')+'<option value="__custom__">Lainnya / ketik sendiri</option>';
  return '<section class="page-hero"><div class="container"><div class="eyebrow">ALATHUB · '+cat.toUpperCase()+'</div><h1>'+cfg.title+'</h1><p>'+cfg.intro+'</p></div></section>'+
    '<section class="section"><div class="container"><div class="catalog-intro"><div><div class="section-kicker">PENCARIAN KHUSUS KATEGORI</div><h2>'+cfg.title+'</h2><p>'+cfg.intro+'</p></div><span class="catalog-category-chip">'+cat+'</span></div>'+
    '<div class="catalog-tools category-tools"><div class="field"><label>'+cfg.keyword.toUpperCase()+'</label><input id="qFilter" placeholder="'+cfg.placeholder+'"></div>'+
    '<div class="field"><label>LOKASI SUPPLIER</label><input id="locFilter" placeholder="Kota / provinsi"></div>'+
    '<div class="field"><label>'+cfg.detailLabel+'</label><input id="detailFilter" placeholder="'+cfg.detailPlaceholder+'"></div>'+(key==='parts'?'<div class="field"><label>PART NUMBER</label><input id="partNumberFilter" placeholder="Contoh: 3970944"></div><div class="field"><label>ORIGINAL / OEM / AFTERMARKET</label><select id="authenticityFilter"><option value="">Semua jenis</option><option>Original</option><option>OEM</option><option>Aftermarket</option></select></div><div class="field"><label>PERSAMAAN / SUBSTITUSI PART</label><input id="equivalentFilter" placeholder="Nomor part pengganti / kompatibel"></div>':'')+
    '<div class="field"><label>'+(key==='commodities'?'KOMODITAS / MATERIAL':key==='services'?'JENIS LAYANAN':key==='parts'?'MEREK UNIT':'MEREK / PRODUSEN')+'</label><select id="brandFilter">'+options(cfg.brandOptions)+'</select><input id="brandCustom" placeholder="Atau ketik nama lain..." style="margin-top:7px"></div>'+
    '<div class="field"><label>'+(key==='commodities'?'GRADE / BENTUK':key==='services'?'SKEMA LAYANAN':'JENIS UNIT / MODEL')+'</label><select id="modelFilter">'+options(cfg.modelOptions)+'</select><input id="modelCustom" placeholder="Atau ketik pilihan lain..." style="margin-top:7px"></div>'+
    (cfg.year?'<div class="field"><label>TAHUN UNIT</label><input id="yearFilter" type="number" min="1950" max="2100" placeholder="Contoh: 2020"></div>':'')+
    (cfg.type?'<div class="field"><label>JENIS TRANSAKSI</label><select id="typeFilter"><option value="">Jual / Rental</option><option>Jual</option><option>Rental</option></select></div>':'')+
    '<button type="button" class="btn btn-outline" id="nearbySearch">⌖ Gunakan lokasi saya</button></div>'+
    '<p class="results-note" id="count"></p><div class="product-grid" id="catalogGrid"><div class="empty">Memuat listing supplier...</div></div>'+
    '<div class="notice">Pilihan merek, jenis unit, komoditas, dan layanan tersedia sebagai pilihan awal. Gunakan kolom custom untuk merek, model, grade, atau layanan lain yang belum tercantum.</div></div></section>';
}
function auth(register){return '<section class="auth-wrap"><aside class="auth-aside"><div class="eyebrow">ALATHUB BUSINESS NETWORK</div><h2>'+(register?'Bangun peluang bisnis Anda bersama AlatHub.':'Selamat datang kembali di AlatHub.')+'</h2><p>'+(register?'Bergabung sebagai buyer atau supplier, perluas jaringan, dan kelola pengadaan bisnis Anda.':'Masuk untuk mengakses marketplace, RFQ, penawaran, dan aktivitas bisnis.')+'</p></aside><form class="auth-form" id="authForm"><h2>'+(register?'Daftar akun bisnis':'Masuk ke akun')+'</h2><p>'+(register?'Lengkapi informasi awal perusahaan Anda.':'Gunakan email dan password akun Anda.')+'</p>'+(register?'<div class="form-row"><label>Nama lengkap</label><input name="full_name" required placeholder="Nama Anda"></div><div class="form-row"><label>Nama perusahaan</label><input name="company_name" required placeholder="PT Nama Perusahaan"></div><div class="form-row"><label>Nomor telepon</label><input name="phone" required placeholder="+62"></div><div class="form-row"><label>Jenis akun</label><select name="role"><option value="buyer">Buyer / Pembeli</option><option value="supplier">Supplier / Penjual</option></select></div>':'')+'<div class="form-row"><label>Email perusahaan</label><input name="email" type="email" required placeholder="nama@perusahaan.com"></div><div class="form-row"><label>Password</label><input name="password" type="password" minlength="8" required placeholder="Minimal 8 karakter"></div><button class="btn btn-primary" style="width:100%">'+(register?'Buat Akun':'Masuk')+'</button><p style="margin-top:18px">'+(register?'Sudah punya akun? <a href="#login">Masuk</a>':'Belum punya akun? <a href="#register">Daftar gratis</a>')+'</p></form></section>'}
function digitalUploadPanel(company){
  if(company.verification_status!=="verified")return '<div class="activity" style="padding:18px;margin-top:20px"><h3>AlatHub Digital · Jual File & Template</h3><div class="notice">Perusahaan harus terverifikasi sebelum mengunggah produk digital.</div></div>';
  return '<div class="activity" style="padding:18px;margin-top:20px"><div class="section-kicker">ALATHUB DIGITAL</div><h3>Jual File Excel, HTML & Template Bisnis</h3><p>Unggah produk digital orisinal. File disimpan privat dan baru dapat tampil setelah lolos pemeriksaan Admin.</p><form id="digitalProductForm" class="catalog-tools" style="grid-template-columns:1fr 1fr"><div class="field"><label>NAMA PRODUK DIGITAL</label><input name="title" required maxlength="120" placeholder="Contoh: Template Cost Control Tambang"></div><div class="field"><label>JENIS FILE</label><select name="file_format" required><option value="xlsx">Excel (.xlsx)</option><option value="xls">Excel lama (.xls)</option><option value="csv">Data CSV (.csv)</option><option value="html">Template HTML (.html)</option><option value="zip">Paket file ZIP (.zip)</option><option value="pdf">E-book / PDF (.pdf)</option><option value="docx">Dokumen Word (.docx)</option><option value="pptx">Presentasi PowerPoint (.pptx)</option></select></div><div class="field"><label>HARGA JUAL (IDR)</label><input name="price" type="number" min="1000" step="1000" required placeholder="Contoh: 150000"></div><div class="field"><label>FILE PRODUK · MAKS. 20 MB</label><input name="digital_file" type="file" accept=".xlsx,.xls,.csv,.html,.htm,.zip,.pdf,.docx,.pptx" required></div><div class="field" style="grid-column:1/-1"><label>RINGKASAN / MANFAAT PRODUK</label><textarea name="short_contents" rows="3" maxlength="1000" required placeholder="Jelaskan isi file, fungsi, dan siapa yang cocok menggunakannya."></textarea></div><div class="field"><label>KOTA</label><input name="location_city" value="'+ahEscape(company.city||'')+'"></div><div class="field"><label>PROVINSI</label><input name="location_province" value="'+ahEscape(company.province||'')+'"></div><button class="btn btn-primary" type="submit">Kirim Produk untuk Pemeriksaan</button></form><div id="digitalSellerStatus" style="margin-top:14px"></div><p class="notice" style="margin-top:12px">Catatan: V1 ini menerima file dan antrean pemeriksaan. Pembelian serta tautan unduh otomatis belum diaktifkan sampai pembayaran terverifikasi.</p></div>';
}
async function createDigitalProduct(e){
  e.preventDefault();
  if(!alathubDb||!alathubCompany){alert('Akun supplier belum siap. Login kembali.');return;}
  const form=e.currentTarget, file=form.digital_file.files[0], format=form.file_format.value;
  const allowed={xlsx:['application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'],xls:['application/vnd.ms-excel','application/octet-stream'],csv:['text/csv','application/vnd.ms-excel','application/octet-stream'],html:['text/html','application/octet-stream'],zip:['application/zip','application/x-zip-compressed','application/octet-stream'],pdf:['application/pdf'],docx:['application/vnd.openxmlformats-officedocument.wordprocessingml.document'],pptx:['application/vnd.openxmlformats-officedocument.presentationml.presentation']};
  const ext=(file?.name.split('.').pop()||'').toLowerCase();
  if(!file||ext!==format||file.size<1||file.size>20*1024*1024){alert('Periksa format file dan pastikan ukurannya tidak lebih dari 20 MB.');return;}
  const mimeMap={xlsx:'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',xls:'application/vnd.ms-excel',csv:'text/csv',html:'text/html',zip:'application/zip',pdf:'application/pdf',docx:'application/vnd.openxmlformats-officedocument.wordprocessingml.document',pptx:'application/vnd.openxmlformats-officedocument.presentationml.presentation'};
  const mime=file.type||mimeMap[format];
  if(file.type&&!allowed[format].includes(file.type)){alert('Jenis konten file tidak sesuai dengan ekstensi yang dipilih.');return;}
  const {data:{user},error:userError}=await alathubDb.auth.getUser();
  if(userError||!user){alert('Sesi login tidak ditemukan. Silakan login kembali.');return;}
  const button=form.querySelector('button[type="submit"]');button.disabled=true;button.textContent='Mengirim produk…';
  let listingId=null,storagePath=null;
  try{
    const listing={company_id:alathubCompany.id,title:form.title.value.trim(),category:'Produk Digital',listing_type:'sale',brand:format.toUpperCase(),unit_type:'File digital',price:Number(form.price.value),price_unit:'IDR',location_city:form.location_city.value.trim(),location_province:form.location_province.value.trim(),description:form.short_contents.value.trim(),image_url:'',status:'draft'};
    const {data:created,error:createError}=await alathubDb.from('listings').insert(listing).select('id').single();
    if(createError)throw createError;
    listingId=created.id;
    const safeName=file.name.normalize('NFKD').replace(/[^a-zA-Z0-9._-]/g,'_').slice(-100)||('product.'+format);
    storagePath=alathubCompany.id+'/'+user.id+'/'+listingId+'/'+crypto.randomUUID()+'-'+safeName;
    const {error:uploadError}=await alathubDb.storage.from('digital-products-private').upload(storagePath,file,{contentType:mime,upsert:false});
    if(uploadError)throw uploadError;
    const {error:assetError}=await alathubDb.from('digital_product_assets').insert({listing_id:listingId,company_id:alathubCompany.id,storage_path:storagePath,original_filename:file.name,mime_type:mime,file_format:format,file_size_bytes:file.size,short_contents:form.short_contents.value.trim(),review_status:'pending'});
    if(assetError)throw assetError;
    alert('Produk digital berhasil dikirim. Produk masuk antrean pemeriksaan Admin dan belum tampil di marketplace.');
    form.reset();loadDigitalSellerStatus(document.getElementById('digitalSellerStatus'));
  }catch(err){
    if(storagePath)await alathubDb.storage.from('digital-products-private').remove([storagePath]);
    alert('Pengiriman produk digital gagal: '+(err.message||err));
  }finally{button.disabled=false;button.textContent='Kirim Produk untuk Pemeriksaan';}
}
async function loadDigitalSellerStatus(target){
  if(!target||!alathubDb||!alathubCompany)return;
  const {data,error}=await alathubDb.from('digital_product_assets').select('id,original_filename,file_format,review_status,review_note,created_at,listings(title,price)').eq('company_id',alathubCompany.id).order('created_at',{ascending:false}).limit(20);
  if(error){target.textContent='Status produk belum dapat dimuat: '+error.message;return;}
  const labels={pending:'Menunggu pemeriksaan',approved:'Disetujui',rejected:'Perlu perbaikan'};
  target.innerHTML=data?.length?'<h4>Produk digital saya</h4><div style="overflow:auto"><table><thead><tr><th>Produk</th><th>File</th><th>Harga</th><th>Status</th><th>Catatan Admin</th></tr></thead><tbody>'+data.map(x=>'<tr><td>'+ahEscape(x.listings?.title||'Produk')+'</td><td>'+ahEscape(x.original_filename)+' · '+ahEscape(x.file_format.toUpperCase())+'</td><td>'+ahEscape(ahMoney(x.listings?.price||0))+'</td><td>'+ahEscape(labels[x.review_status]||x.review_status)+'</td><td>'+ahEscape(x.review_note||'—')+'</td></tr>').join('')+'</tbody></table></div>':'<p>Belum ada produk digital yang dikirim.</p>';
}
function digitalMarketplacePage(){
  return '<section class="page-hero"><div class="container"><div class="eyebrow">ALATHUB · DIGITAL MARKETPLACE</div><h1>Produk Digital & Template Bisnis</h1><p>Temukan template Excel, file HTML, e-book, dokumen, dan perangkat kerja digital untuk operasional bisnis.</p></div></section><section class="section"><div class="container"><div class="catalog-intro"><div><div class="section-kicker">PRODUK DIGITAL TERKURASI</div><h2>File dan template dari supplier AlatHub</h2><p>Produk ditampilkan setelah pemeriksaan Admin. File sumber tetap privat dan hanya diberikan setelah pembayaran terkonfirmasi.</p></div><a class="btn btn-primary" href="#register">Daftar sebagai Penjual</a></div><div id="digitalMarketplaceGrid" class="product-grid"><div class="notice">Memuat produk digital…</div></div><div class="activity" style="padding:20px;margin-top:32px"><div class="section-kicker">AREA PEMBELI</div><h2 style="font:800 22px Manrope">Pesanan & Unduhan Saya</h2><div id="digitalMyOrders"><div class="notice">Memuat pesanan…</div></div></div><p class="notice" style="margin-top:18px">Pembayaran menggunakan Midtrans. Status lunas hanya diperbarui melalui notifikasi pembayaran yang telah diverifikasi di server.</p></div></section>';
}
async function loadDigitalMarketplace(){
  const grid=document.getElementById('digitalMarketplaceGrid');if(!grid||!alathubDb)return;
  const {data:{user}}=await alathubDb.auth.getUser();
  let canBuy=!user;
  let accountRole='';
  if(user){
    const {data:profile}=await alathubDb.from('profiles').select('role').eq('id',user.id).maybeSingle();
    accountRole=profile?.role||'';
    canBuy=['buyer','supplier'].includes(accountRole);
  }
  const {data,error}=await alathubDb.from('digital_product_assets').select('id,file_format,short_contents,created_at,listings!inner(id,title,price,location_city,location_province,description,status)').eq('review_status','approved').eq('listings.status','published').order('created_at',{ascending:false});
  if(error){grid.innerHTML='<div class="notice">Produk digital belum dapat dimuat. '+ahEscape(error.message)+'</div>';return;}
  if(!data?.length){grid.innerHTML='<div class="empty" style="grid-column:1/-1">Belum ada produk digital yang disetujui. Supplier terverifikasi dapat mengirim template melalui Dashboard.</div>';return;}
  const accessNote=user&&!canBuy?'<div class="notice" style="grid-column:1/-1">Akun '+ahEscape(accountRole||'ini')+' tidak memiliki akses pembelian. Silakan gunakan akun Buyer atau Supplier.</div>':'';
  grid.innerHTML=accessNote+data.map(x=>{const l=x.listings||{};const action=canBuy?'<button class="btn btn-primary btn-sm" type="button" data-digital-buy="'+ahEscape(l.id)+'">Beli & Bayar</button>':user?'<button class="btn btn-outline btn-sm" type="button" disabled title="Akun tidak memiliki akses pembelian">Khusus Buyer/Supplier</button>':'<button class="btn btn-primary btn-sm" type="button" data-digital-buy="'+ahEscape(l.id)+'">Login untuk membeli</button>';return '<article class="product"><div class="product-photo" style="background:linear-gradient(135deg,#10243b,#285b78);display:grid;place-items:center;color:white;font-size:40px;font-weight:800">'+ahEscape(x.file_format.toUpperCase())+'</div><div class="product-body"><span class="tag">Produk digital terverifikasi</span><h3>'+ahEscape(l.title||'Produk Digital')+'</h3><div class="meta">'+ahEscape([l.location_city,l.location_province].filter(Boolean).join(', ')||'Supplier AlatHub')+'</div><p>'+ahEscape(x.short_contents||l.description||'')+'</p><div class="price">'+ahEscape(ahMoney(l.price||0))+'</div><div class="product-foot"><span class="verified">✓ Lolos pemeriksaan</span>'+action+'</div></div></article>';}).join('');
}
async function createDigitalCheckout(listingId){
  if(!alathubDb){alert('Layanan akun belum tersedia.');return;}
  const {data:{user},error:authError}=await alathubDb.auth.getUser();
  if(authError||!user){location.hash='login';return;}
  const button=document.querySelector('[data-digital-buy="'+CSS.escape(listingId)+'"]');
  if(button){button.disabled=true;button.textContent='Menyiapkan pembayaran…';}
  try{
    const {data,error}=await alathubDb.functions.invoke('digital-create-payment',{body:{listing_id:listingId}});
    if(error)throw error;
    if(!data?.success||!data.redirect_url)throw new Error(data?.error||'Halaman pembayaran belum tersedia.');
    location.assign(data.redirect_url);
  }catch(err){
    let detail=err?.message||String(err||'Kesalahan tidak diketahui');
    try{
      const response=err?.context;
      if(response && typeof response.clone==='function'){
        const payload=await response.clone().json();
        detail=payload?.error||payload?.message||payload?.msg||detail;
        if(payload?.detail)detail+=' — '+payload.detail;
        if(payload?.code)detail+=' ('+payload.code+')';
      }
    }catch(_){}
    console.error('AlatHub digital payment error',err);
    alert('Pembayaran belum dapat dimulai: '+detail);
    if(button){button.disabled=false;button.textContent='Beli & Bayar';}
  }
}
async function downloadDigitalOrder(orderId){
  try{
    const {data,error}=await alathubDb.functions.invoke('digital-download',{body:{order_id:orderId}});
    if(error)throw error;
    if(!data?.download_url)throw new Error(data?.error||'Tautan unduhan tidak tersedia.');
    window.open(data.download_url,'_blank','noopener');
  }catch(err){alert('Unduhan belum dapat diberikan: '+(err.message||err));}
}
async function loadMyDigitalOrders(){
  const target=document.getElementById('digitalMyOrders');if(!target)return;
  if(!alathubDb){target.innerHTML='<p>Silakan login untuk melihat pesanan.</p>';return;}
  const {data:{user},error:authError}=await alathubDb.auth.getUser();
  if(authError||!user){target.innerHTML='<p><a href="#login">Masuk</a> untuk melihat riwayat pembelian dan unduhan Anda.</p>';return;}
  const {data,error}=await alathubDb.from('digital_orders').select('id,provider_order_id,amount,payment_status,redirect_url,created_at,listings(title)').eq('buyer_user_id',user.id).order('created_at',{ascending:false}).limit(30);
  if(error){target.innerHTML='<p class="notice">Riwayat pesanan belum dapat dimuat: '+ahEscape(error.message)+'</p>';return;}
  const labels={pending:'Menunggu pembayaran',paid:'Lunas',failed:'Gagal',expired:'Kedaluwarsa',cancelled:'Dibatalkan',refunded:'Dikembalikan',review:'Perlu pemeriksaan'};
  if(!data?.length){target.innerHTML='<p>Belum ada pembelian produk digital.</p>';return;}
  target.innerHTML='<div style="overflow:auto"><table><thead><tr><th>Produk</th><th>Nomor pesanan</th><th>Total</th><th>Status</th><th>Aksi</th></tr></thead><tbody>'+data.map(o=>{
    const action=o.payment_status==='paid'?'<button class="btn btn-primary btn-sm" data-digital-download="'+ahEscape(o.id)+'">Unduh file</button>':o.payment_status==='pending'&&o.redirect_url?'<a class="btn btn-outline btn-sm" href="'+ahEscape(o.redirect_url)+'" target="_blank" rel="noopener">Lanjutkan bayar</a>':'—';
    return '<tr><td>'+ahEscape(o.listings?.title||'Produk Digital')+'</td><td>'+ahEscape(o.provider_order_id)+'</td><td>'+ahEscape(ahMoney(o.amount))+'</td><td>'+ahEscape(labels[o.payment_status]||o.payment_status)+'</td><td>'+action+'</td></tr>';
  }).join('')+'</tbody></table></div><button class="btn btn-outline btn-sm" type="button" id="refreshDigitalOrders" style="margin-top:12px">Perbarui status pesanan</button>';
  document.getElementById('refreshDigitalOrders')?.addEventListener('click',loadMyDigitalOrders);
}
function dashboard(){return '<section class="page-hero"><div class="container"><div class="eyebrow">AREA PENGGUNA</div><h1>Dashboard AlatHub</h1><p>Ringkasan aktivitas pengadaan, penawaran, dan transaksi bisnis Anda.</p></div></section><section class="section"><div class="container dashboard"><aside class="side-menu"><a class="active" href="#dashboard">Ringkasan</a><a href="#dashboard">RFQ Saya</a><a href="#dashboard">Penawaran</a><a href="#dashboard">Purchase Order</a><a href="#dashboard">Pembayaran</a><a href="#dashboard">Profil Perusahaan</a></aside><div><h2 style="font:800 22px Manrope;margin-top:0">Ringkasan aktivitas</h2><div class="notice">Dashboard ini merupakan preview UI. Data akun dan transaksi akan ditampilkan setelah API backend terhubung.</div><div class="stats"><div class="stat"><span>RFQ aktif</span><strong>0</strong></div><div class="stat"><span>Penawaran diterima</span><strong>0</strong></div><div class="stat"><span>Purchase Order</span><strong>0</strong></div></div><div class="activity"><table><thead><tr><th>Aktivitas</th><th>Status</th><th>Pembaruan</th></tr></thead><tbody><tr><td>Belum ada aktivitas</td><td>—</td><td>—</td></tr></tbody></table></div></div></div></section>'}
function applyCatalogFilters(){const key=location.hash.slice(1),cat=catKey[key];let list=products.filter(p=>p.cat===cat);const q=(document.getElementById('qFilter')?.value||'').toLowerCase(),loc=(document.getElementById('locFilter')?.value||'').toLowerCase(),brand=document.getElementById('brandFilter')?.value||'',year=document.getElementById('yearFilter')?.value||'',type=document.getElementById('typeFilter')?.value||'';list=list.filter(p=>(p.title+' '+p.meta).toLowerCase().includes(q)&&(!loc||p.loc.toLowerCase().includes(loc))&&(!brand||p.brand===brand)&&(!year||String(p.year)===year)&&(!type||p.type===type));if(userPosition)list.sort((a,b)=>distanceKm(userPosition,a.coords)-distanceKm(userPosition,b.coords));document.getElementById('catalogGrid').innerHTML=list.map(p=>productCard(userPosition?{...p,meta:p.meta+' · '+Math.round(distanceKm(userPosition,p.coords))+' km dari Anda'}:p)).join('')||'<div class="empty">Tidak ada listing yang cocok. Ubah kata kunci atau filter pencarian.</div>';document.getElementById('count').textContent='Menampilkan '+list.length+' listing'+(userPosition?' · Diurutkan berdasarkan jarak terdekat':'')}
/* Supabase integration: authentication, company profile, and live marketplace data. */
const alathubDb = window.supabase && window.ALATHUB_SUPABASE_URL && window.ALATHUB_SUPABASE_KEY
  ? window.supabase.createClient(window.ALATHUB_SUPABASE_URL, window.ALATHUB_SUPABASE_KEY)
  : null;

// --- AlatHub authenticated MVP workspace ---
let alathubCompany = null;
let alathubProfile = null;
let liveCatalogItems = null;
const ahEscape = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const ahMoney = value => value == null ? 'Minta penawaran' : new Intl.NumberFormat('id-ID',{style:'currency',currency:'IDR',maximumFractionDigits:0}).format(Number(value));
function listingKey(p){return String(p.id||('demo-'+(p.title||'listing').toLowerCase().normalize('NFD').replace(/[\\u0300-\\u036f]/g,'').replace(/[^a-z0-9]+/g,'-').replace(/^-|-$/g,'')))}
function productCard(p){
  let image='https://images.unsplash.com/photo-1504307651254-35680f356dfd?auto=format&fit=crop&w=900&q=85';
  const candidate=(Array.isArray(p.images)&&p.images.length?p.images[0]:p.img)||image;
  try{const u=new URL(candidate,location.href);if(u.protocol==='https:'&&/\.(?:jpe?g|png|webp|gif|avif)(?:$|[?#])/i.test(u.pathname+u.search))image=u.href}catch(_){}
  const href='#listing/'+encodeURIComponent(listingKey(p));
  return '<article class="product"><a class="product-detail-image" href="'+href+'" aria-label="Lihat detail '+ahEscape(p.title)+'"><div class="product-photo"><img loading="lazy" src="'+ahEscape(image)+'" alt="'+ahEscape(p.title)+'"><span class="tag">'+ahEscape(p.tag||'Listing')+'</span></div></a><div class="product-body"><h3><a class="product-title-link" href="'+href+'">'+ahEscape(p.title)+'</a></h3><div class="meta"><span>⌖ '+ahEscape(p.loc||'Lokasi belum dicantumkan')+'</span><span>'+ahEscape(p.brand||'')+' · '+ahEscape(p.year||'')+' · '+ahEscape(p.meta||'')+'</span></div>'+(p.cat==='Spare Part'?(()=>{const m=sparePartMetadata(p.description);return '<div class="meta"><span>Part Number: '+ahEscape(m.partNumber||'—')+'</span><span>'+ahEscape(m.authenticity||'Jenis belum dicantumkan')+(m.equivalent?' · Persamaan: '+ahEscape(m.equivalent):'')+'</span></div>'})():'')+'<div class="price">'+ahEscape(p.price||'Minta penawaran')+' <small>'+(p.type==='Rental'?'/ hari':'')+'</small></div><div class="product-foot"><span class="verified">'+(p.id?'✓ Supplier terdaftar':'Contoh listing')+'</span><a class="quote-link" href="'+href+'">Lihat detail →</a></div></div></article>';
}
function listingDetailPage(){
  return '<section class="page-hero"><div class="container"><div class="eyebrow">ALATHUB · DETAIL LISTING</div><h1>Detail iklan</h1><p>Informasi lengkap produk, unit, komoditas, rental, atau jasa dari supplier.</p></div></section><section class="section"><div class="container" id="listingDetailRoot"><div class="notice">Memuat detail iklan...</div></div></section>';
}
async function loadListingDetail(id){
  const root=document.getElementById('listingDetailRoot');if(!root)return;
  let p=products.find(x=>listingKey(x)===id);
  let supplier='Contoh data AlatHub — bukan penawaran supplier aktif',description='';
  if(!p&&alathubDb){
    const {data,error}=await alathubDb.from('listings').select('id,title,category,listing_type,brand,unit_type,unit_year,price,price_unit,location_city,location_province,description,image_url,image_urls,companies(name)').eq('id',id).eq('status','published').maybeSingle();
    if(error){console.error('Detail listing:',error.message)}
    if(data){p={id:data.id,title:data.title,cat:data.category,type:data.listing_type==='rental'?'Rental':data.listing_type==='service'?'Jasa':'Jual',brand:data.brand||'',year:data.unit_year||'',loc:[data.location_city,data.location_province].filter(Boolean).join(', '),price:ahMoney(data.price),meta:data.unit_type||'',unit_type:data.unit_type||'',price_unit:data.price_unit||'',img:data.image_url||'',images:data.image_urls||[],tag:data.listing_type==='rental'?'Rental':data.listing_type==='service'?'Jasa':'Listing',description:data.description||''};supplier=data.companies?.name||supplier}
  }
  if(location.hash!=='#listing/'+encodeURIComponent(id)||!root.isConnected)return;
  if(!p){root.innerHTML='<div class="empty">Iklan tidak ditemukan, sudah tidak dipublikasikan, atau tidak dapat diakses. <a href="#equipment">Kembali ke marketplace</a>.</div>';return}
  description=p.description||p.meta||'Supplier belum menambahkan deskripsi lebih lanjut.';
  const fallbackImage='https://images.unsplash.com/photo-1504307651254-35680f356dfd?auto=format&fit=crop&w=1200&q=85';
  const imageCandidates=[...(Array.isArray(p.images)?p.images:[]),p.img].filter(Boolean);
  const validImages=imageCandidates.filter(url=>{try{const u=new URL(url,location.href);return u.protocol==='https:'&&/\.(?:jpe?g|png|webp|gif|avif)(?:$|[?#])/i.test(u.pathname+u.search)}catch(_){return false}});
  const image=validImages[0]||fallbackImage;
  const partMeta=p.cat==='Spare Part'?sparePartMetadata(description):{};
  const fields=[['Kategori',p.cat],['Jenis transaksi',p.type],['Merek unit',p.brand],['Tahun unit',p.year],['Lokasi supplier',p.loc],['Model / spesifikasi',p.unit_type||p.meta],...(p.cat==='Spare Part'?[['Part Number',partMeta.partNumber],['Keaslian',partMeta.authenticity],['Persamaan / substitusi',partMeta.equivalent]]:[]),['Satuan harga',p.price_unit],['Supplier',supplier]];
  const gallery=validImages.length>1?'<div class="listing-photo-gallery">'+validImages.slice(1,8).map((url,i)=>'<img loading="lazy" src="'+ahEscape(url)+'" alt="Foto '+(i+2)+' '+ahEscape(p.title)+'">').join('')+'</div>':'';
  root.innerHTML='<a class="back-market-link" href="#'+(Object.keys(catKey).find(k=>catKey[k]===p.cat)||'equipment')+'">← Kembali ke hasil marketplace</a><div class="listing-detail-layout"><div class="listing-detail-main"><div class="listing-detail-photo"><img src="'+ahEscape(image)+'" alt="'+ahEscape(p.title)+'" onerror="this.src=\''+fallbackImage+'\'"></div>'+gallery+'<div class="listing-detail-content"><div class="section-kicker">INFORMASI IKLAN</div><h2>'+ahEscape(p.title)+'</h2><div class="listing-detail-description">'+ahEscape(description)+'</div><h3>Spesifikasi dan informasi</h3><div class="listing-spec-grid">'+fields.filter(x=>x[1]!==undefined&&x[1]!==null&&String(x[1]).trim()!=='').map(x=>'<div class="listing-spec"><span>'+ahEscape(x[0])+'</span><b>'+ahEscape(x[1])+'</b></div>').join('')+'</div></div></div><aside class="listing-detail-aside"><span class="tag-static">'+ahEscape(p.tag||'Listing AlatHub')+'</span><div class="listing-detail-price">'+ahEscape(p.price||'Minta penawaran')+'</div><p class="listing-detail-location">⌖ '+ahEscape(p.loc||'Lokasi belum dicantumkan')+'</p><div class="notice">Hubungi supplier melalui proses permintaan penawaran AlatHub agar kebutuhan dan komunikasi tercatat.</div><a class="btn btn-primary detail-quote-button" href="#login">Masuk untuk meminta penawaran</a><a class="btn btn-outline detail-quote-button" href="#register">Daftar sebagai buyer</a></aside></div>';
}
function auth(register){
  return '<section class="auth-wrap"><aside class="auth-aside"><div class="eyebrow">ALATHUB BUSINESS NETWORK</div><h2>'+(register?'Bangun peluang bisnis Anda bersama AlatHub.':'Selamat datang kembali di AlatHub.')+'</h2><p>'+(register?'Buat akun buyer atau supplier untuk mulai menggunakan jaringan pengadaan AlatHub.':'Masuk untuk mengelola perusahaan, listing, RFQ, dan penawaran.')+'</p><div class="notice">Akun baru mungkin perlu verifikasi email sebelum dapat masuk. Profil perusahaan supplier akan berstatus menunggu verifikasi admin.</div></aside><form class="auth-form" id="authForm"><h2>'+(register?'Daftar akun bisnis':'Masuk ke akun')+'</h2><p>'+(register?'Gunakan email aktif perusahaan Anda.':'Masukkan email dan password akun AlatHub.')+'</p>'+(register?'<div class="form-row"><label>Nama lengkap</label><input name="full_name" autocomplete="name" required placeholder="Nama Anda"></div><div class="form-row"><label>Nama perusahaan</label><input name="company_name" required placeholder="PT Nama Perusahaan"></div><div class="form-row"><label>Nomor telepon</label><input name="phone" autocomplete="tel" required placeholder="+62"></div><div class="form-row"><label>Jenis akun</label><select name="role"><option value="buyer">Buyer / Pembeli</option><option value="supplier">Supplier / Penjual</option></select></div>':'')+'<div class="form-row"><label>Email perusahaan</label><input name="email" type="email" autocomplete="email" required placeholder="nama@perusahaan.com"></div><div class="form-row"><label>Password</label><input name="password" type="password" autocomplete="'+(register?'new-password':'current-password')+'" minlength="8" required placeholder="Minimal 8 karakter"></div><button class="btn btn-primary" type="submit" style="width:100%">'+(register?'Buat Akun':'Masuk')+'</button><p style="margin-top:18px">'+(register?'Sudah punya akun? <a href="#login">Masuk</a>':'Belum punya akun? <a href="#register">Daftar gratis</a>')+'</p></form></section>';
}
async function loadLiveListings(){
  if(!alathubDb) return;
  const requestedHash=location.hash;
  const grid=document.getElementById('catalogGrid');
  if(!grid) return;
  const category=catKey[location.hash.slice(1)];
  const {data,error}=await alathubDb.from('listings')
    .select('id,title,category,listing_type,brand,unit_type,unit_year,price,price_unit,location_city,location_province,description,image_url,image_urls,companies(name)')
    .eq('status','published').eq('category',category).order('created_at',{ascending:false}).limit(100);
  if(location.hash!==requestedHash||!grid.isConnected)return;
  if(error){console.error('AlatHub listing fetch:',error.message);liveCatalogItems=[];applyCatalogFilters();return;}
  const published=(data||[]).map(x=>({
    id:x.id,title:x.title,cat:x.category,type:x.listing_type==='rental'?'Rental':x.listing_type==='service'?'Jasa':'Jual',
    brand:x.brand||'',year:x.unit_year||'—',loc:[x.location_city,x.location_province].filter(Boolean).join(', '),
    coords:null,price:ahMoney(x.price),meta:[x.unit_type,x.price_unit,x.companies?.name||'Supplier AlatHub'].filter(Boolean).join(' · '),unit_type:x.unit_type||'',price_unit:x.price_unit||'',description:x.description||'',
    img:x.image_url||'',images:Array.isArray(x.image_urls)?x.image_urls:[],
    tag:x.listing_type==='rental'?'Rental':x.listing_type==='service'?'Jasa':'Listing'
  }));
  // Public marketplace displays only listings published by suppliers.
  liveCatalogItems=published;
  applyCatalogFilters();
  const notice=document.querySelector('.catalog-tools')?.parentElement?.querySelector('.notice');
  if(notice) notice.textContent=published.length
    ?'Menampilkan listing aktif yang dipublikasikan supplier di database AlatHub.'
    :'Belum ada iklan aktif pada kategori ini. Iklan akan muncul setelah Supplier menerbitkannya dan perusahaan terverifikasi.';
}
function applyCatalogFilters(){
  const key=location.hash.slice(1),source=liveCatalogItems||[];
  const value=id=>(document.getElementById(id)?.value||'').trim();
  const q=value('qFilter').toLowerCase(),loc=value('locFilter').toLowerCase(),detail=value('detailFilter').toLowerCase();
  const brandSelect=value('brandFilter'),brandCustom=value('brandCustom'),modelSelect=value('modelFilter'),modelCustom=value('modelCustom');
  const brand=brandCustom|| (brandSelect==='__custom__'?'':brandSelect),model=modelCustom||(modelSelect==='__custom__'?'':modelSelect);
  const partNumber=value('partNumberFilter').toLowerCase(),authenticity=value('authenticityFilter').toLowerCase(),equivalent=value('equivalentFilter').toLowerCase();
  const year=value('yearFilter'),type=value('typeFilter');
  let list=source.filter(p=>{
    const searchable=[p.title,p.meta,p.unit_type,p.description,p.brand,p.year,p.tag].filter(Boolean).join(' ').toLowerCase();
    return (!q||searchable.includes(q))&&(!detail||searchable.includes(detail))&&(!loc||(p.loc||'').toLowerCase().includes(loc))&&
      (!brand||searchable.includes(brand.toLowerCase()))&&(!model||searchable.includes(model.toLowerCase()))&&
      (!year||String(p.year)===year)&&(!type||p.type===type)&&
      (key!=='parts'||(!partNumber||searchable.includes(partNumber))&&(!authenticity||searchable.includes(authenticity))&&(!equivalent||searchable.includes(equivalent)));
  });
  const hasCoordinates=list.some(p=>Array.isArray(p.coords)&&p.coords.length===2&&p.coords.every(Number.isFinite));
  if(userPosition&&hasCoordinates)list=list.slice().sort((a,b)=>{
    const da=Array.isArray(a.coords)?distanceKm(userPosition,a.coords):Infinity;
    const db=Array.isArray(b.coords)?distanceKm(userPosition,b.coords):Infinity;
    return da-db;
  });
  const grid=document.getElementById('catalogGrid');if(!grid)return;
  grid.innerHTML=list.map(p=>productCard(p)).join('')||'<div class="empty">'+'Belum ada iklan supplier aktif yang sesuai. Supplier dapat menerbitkan iklan setelah perusahaan terverifikasi.'+'</div>';
  const count=document.getElementById('count');
  if(count)count.textContent='Menampilkan '+list.length+' iklan supplier aktif'+(userPosition?(hasCoordinates?' · Diurutkan berdasarkan jarak':' · Koordinat supplier belum tersedia untuk pengurutan jarak'):'');
}
async function getWorkspaceContext(){
  const {data:{user},error}=await alathubDb.auth.getUser();
  if(error||!user) return {user:null};
  const [p,c]=await Promise.all([
    alathubDb.from('profiles').select('id,full_name,phone,role').eq('id',user.id).maybeSingle(),
    alathubDb.from('companies').select('id,name,business_type,phone,city,province,address,description,verification_status,created_at').eq('owner_id',user.id).order('created_at',{ascending:true})
  ]);
  if(p.error) throw p.error; if(c.error) throw c.error;
  const companies=c.data||[];
  let activeCompanyId=null;
  try{activeCompanyId=localStorage.getItem('alathub_active_company_id')}catch(_){}
  const selectedCompany=companies.find(item=>item.id===activeCompanyId)||companies[0]||null;
  alathubProfile=p.data; alathubCompany=selectedCompany;
  return {user,profile:p.data,company:selectedCompany,companies};
}
function dashboard(){
  return '<section class="page-hero"><div class="container"><div class="eyebrow">AREA PENGGUNA</div><h1>Dashboard AlatHub</h1><p>Kelola profil perusahaan, listing, permintaan penawaran, dan aktivitas pengadaan.</p></div></section><section class="section"><div class="container" id="workspaceRoot"><div class="notice">Memuat data akun dan perusahaan...</div></div></section>';
}
function companySwitcherMarkup(companies,activeId){
  if(!Array.isArray(companies)||companies.length<2)return '';
  const labels={buyer:'Buyer',supplier:'Supplier',both:'Buyer & Supplier'};
  return '<div class="activity" style="padding:14px 18px;margin-bottom:18px"><label for="activeCompanySelect" style="display:block;font-weight:700;margin-bottom:8px">PERUSAHAAN AKTIF</label><select id="activeCompanySelect" style="width:100%;max-width:520px;padding:11px;border:1px solid #d5dde7;border-radius:8px">'+companies.map(c=>'<option value="'+ahEscape(c.id)+'" '+(c.id===activeId?'selected':'')+'>'+ahEscape(c.name)+' · '+ahEscape(labels[c.business_type]||c.business_type)+' · '+ahEscape(c.verification_status||'pending')+'</option>').join('')+'</select><small style="display:block;margin-top:7px;color:#718096">Pilih perusahaan untuk mengganti akses dan aktivitas Buyer atau Supplier.</small></div>';
}
function ahCatalogOptionMarkup(items){
  return '<option value="">Pilih...</option>'+items.map(x=>'<option value="'+ahEscape(x)+'">'+ahEscape(x)+'</option>').join('')+'<option value="__custom__">Lainnya / ketik sendiri</option>';
}
function ahSupplierCategoryConfig(category){
  const key=Object.keys(catKey).find(k=>catKey[k]===category)||'equipment';
  return catalogConfig[key]||catalogConfig.equipment;
}
async function loadWorkspace(){
  const root=document.getElementById('workspaceRoot'); if(!root||!alathubDb)return;
  try{
    const ctx=await getWorkspaceContext();
    if(!ctx.user){root.innerHTML='<div class="empty">Anda belum login. <a href="#login">Masuk ke akun AlatHub</a> untuk membuka dashboard.</div>';return;}
    if(!ctx.company){root.innerHTML='<div class="empty">Profil perusahaan belum tersedia. Silakan hubungi admin AlatHub untuk bantuan.</div>';return;}
    const c=ctx.company, supplier=['supplier','both'].includes(c.business_type), buyer=['buyer','both'].includes(c.business_type);
    const [myListings,myRfqs,openRfqs,myQuotes]=await Promise.all([
      alathubDb.from('listings').select('id,title,status,category,listing_type,brand,unit_type,unit_year,price,price_unit,location_city,location_province,description,image_url,image_urls,created_at,archived_at').eq('company_id',c.id).order('created_at',{ascending:false}).limit(30),
      alathubDb.from('rfqs').select('id,title,status,category,created_at').eq('buyer_company_id',c.id).order('created_at',{ascending:false}).limit(30),
      supplier?alathubDb.from('rfqs').select('id,title,category,description,quantity,unit,delivery_city,delivery_province,deadline').eq('status','open').order('created_at',{ascending:false}).limit(30):Promise.resolve({data:[],error:null}),
      alathubDb.from('rfq_quotes').select('id,rfq_id,price,status,created_at,rfqs(title)').eq('supplier_company_id',c.id).order('created_at',{ascending:false}).limit(30)
    ]);
    for(const r of [myListings,myRfqs,openRfqs,myQuotes])if(r.error)throw r.error;
    const ownRfqIds=(myRfqs.data||[]).map(x=>x.id);
    const receivedQuotes=ownRfqIds.length
      ? await alathubDb.from('rfq_quotes').select('id,rfq_id,price,status,lead_time_days,notes,companies(name),rfqs(title)').in('rfq_id',ownRfqIds).order('created_at',{ascending:false})
      : {data:[],error:null};
    if(receivedQuotes.error)throw receivedQuotes.error;
    const status=c.verification_status==='verified'?'Terverifikasi':c.verification_status==='rejected'?'Ditolak':c.verification_status==='suspended'?'Ditangguhkan':'Menunggu verifikasi';
    root.innerHTML='<div class="dashboard"><aside class="side-menu"><a class="active" href="#dashboard">Ringkasan</a><a href="#dashboard">Profil Perusahaan</a><a href="#equipment">Marketplace</a></aside><div>'+companySwitcherMarkup(ctx.companies,c.id)+'<div class="section-head"><div><div class="section-kicker">AKUN '+ahEscape(ctx.profile?.role||'USER').toUpperCase()+'</div><h2>'+ahEscape(c.name)+'</h2><p>'+ahEscape([c.city,c.province].filter(Boolean).join(', ')||'Lokasi belum diisi')+' · Status: <b>'+status+'</b></p></div></div><div class="stats"><div class="stat"><span>Listing saya</span><strong>'+(myListings.data||[]).filter(x=>x.status!=='archived').length+'</strong></div><div class="stat"><span>RFQ saya</span><strong>'+(myRfqs.data||[]).length+'</strong></div><div class="stat"><span>Penawaran saya</span><strong>'+(myQuotes.data||[]).length+'</strong></div></div><div class="activity" style="padding:18px;margin-top:20px"><h3>Profil perusahaan</h3><form id="companyProfileForm" class="catalog-tools" style="grid-template-columns:1fr 1fr"><div class="field"><label>NAMA PERUSAHAAN</label><input name="name" required value="'+ahEscape(c.name)+'"></div><div class="field"><label>TELEPON</label><input name="phone" value="'+ahEscape(c.phone)+'"></div><div class="field"><label>KOTA</label><input name="city" value="'+ahEscape(c.city)+'"></div><div class="field"><label>PROVINSI</label><input name="province" value="'+ahEscape(c.province)+'"></div><div class="field" style="grid-column:1/-1"><label>ALAMAT</label><input name="address" value="'+ahEscape(c.address)+'"></div><div class="field" style="grid-column:1/-1"><label>DESKRIPSI</label><input name="description" value="'+ahEscape(c.description)+'"></div><button class="btn btn-primary" type="submit">Simpan Profil</button></form></div>'+
    (supplier?'<div class="activity" style="padding:18px;margin-top:20px"><h3>Dokumen Verifikasi Supplier</h3><p>Unggah dokumen legalitas perusahaan untuk diperiksa Admin AlatHub. Format PDF/JPG/PNG, maksimal 10 MB per file.</p><form id="verificationDocumentForm" class="catalog-tools" style="grid-template-columns:1fr 1fr"><div class="field"><label>JENIS DOKUMEN</label><select name="document_type" required><option value="nib">NIB</option><option value="npwp">NPWP</option><option value="deed">Akta perusahaan</option><option value="business_license">Izin usaha / dokumen legalitas</option><option value="other">Dokumen pendukung lainnya</option></select></div><div class="field"><label>FILE DOKUMEN</label><input name="document_file" type="file" accept=".pdf,.jpg,.jpeg,.png,application/pdf,image/jpeg,image/png" required></div><button class="btn btn-primary" type="submit">Unggah Dokumen</button></form><div id="supplierDocumentList" style="margin-top:14px">Memuat dokumen…</div></div>':'')+
    (supplier?'<div class="activity" style="padding:18px;margin-top:20px"><h3>Buat listing supplier</h3>'+(c.verification_status!=='verified'?'<div class="notice">Perusahaan belum diverifikasi. Listing publik dan pengiriman penawaran belum dapat dilakukan.</div>':'')+'<form id="listingForm" class="catalog-tools" style="grid-template-columns:1fr 1fr"><div class="field"><label>NAMA PRODUK / UNIT / JASA</label><input name="title" required></div><div class="field"><label>KATEGORI</label><select name="category" id="listingCategory"><option>Alat Berat</option><option>Spare Part</option><option>Rental</option><option>Komoditas</option><option>Jasa Bisnis</option></select></div><div class="field"><label>JENIS TRANSAKSI</label><select name="listing_type"><option value="sale">Jual</option><option value="rental">Rental</option><option value="service">Jasa</option></select></div><div class="field"><label id="listingBrandLabel">MEREK / PRODUSEN</label><select id="listingBrandSelect">'+ahCatalogOptionMarkup(catalogConfig.equipment.brandOptions)+'</select><input id="listingBrandCustom" placeholder="Atau ketik merek / nama lain..."><input type="hidden" name="brand" id="listingBrandValue"></div><div class="field"><label id="listingModelLabel">JENIS UNIT / MODEL</label><select id="listingModelSelect">'+ahCatalogOptionMarkup(catalogConfig.equipment.modelOptions)+'</select><input id="listingModelCustom" placeholder="Atau ketik model / spesifikasi lain..."><input type="hidden" name="unit_type" id="listingModelValue"></div><div class="field"><label>TAHUN UNIT</label><input name="unit_year" type="number" min="1950" max="2100"></div><div class="field"><label>HARGA (IDR)</label><input name="price" type="number" min="0"></div><div class="field"><label>KOTA</label><input name="location_city"></div><div class="field"><label>PROVINSI</label><input name="location_province"></div><div class="field" style="grid-column:1/-1"><label>FOTO PRODUK / UNIT (WAJIB, MAKS. 8 FOTO)</label><input name="listing_photos" type="file" accept="image/jpeg,image/png,image/webp" multiple required><small>Format JPG, PNG, WEBP · Maksimal 8 MB per foto. Foto pertama menjadi foto utama.</small><div id="listingPhotoPreview" class="photo-upload-preview"></div></div><div class="field" style="grid-column:1/-1"><label>ATAU URL FOTO EKSTERNAL (OPSIONAL)</label><input name="image_url" type="url" placeholder="https://..."></div><div id="listingSparePartFields" class="field" style="grid-column:1/-1;display:none"><div class="catalog-tools" style="grid-template-columns:repeat(auto-fit,minmax(180px,1fr))"><div class="field"><label>PART NUMBER</label><input id="listingPartNumber" placeholder="Nomor part utama"></div><div class="field"><label>JENIS KEASLIAN</label><select id="listingAuthenticity"><option value="">Pilih jenis</option><option>Original</option><option>OEM</option><option>Aftermarket</option></select></div><div class="field"><label>PERSAMAAN / SUBSTITUSI PART</label><input id="listingEquivalent" placeholder="Nomor part pengganti / kompatibel"></div></div></div><div class="field" style="grid-column:1/-1"><label>DESKRIPSI</label><input name="description"></div><button class="btn btn-primary" type="submit" '+(c.verification_status!=='verified'?'disabled':'')+'>Terbitkan Listing</button></form></div>':'')+
    (buyer?'<div class="activity" style="padding:18px;margin-top:20px"><h3>Buat permintaan penawaran (RFQ)</h3><form id="rfqForm" class="catalog-tools" style="grid-template-columns:1fr 1fr"><div class="field"><label>JUDUL KEBUTUHAN</label><input name="title" required></div><div class="field"><label>KATEGORI</label><select name="category" id="rfqCategory" required><option value="">Pilih kategori</option><option>Alat Berat</option><option>Spare Part</option><option>Rental</option><option>Komoditas</option><option>Jasa Bisnis</option></select></div><div class="field"><label id="rfqBrandLabel">MEREK / PRODUSEN</label><select id="rfqBrandSelect">'+ahCatalogOptionMarkup(catalogConfig.equipment.brandOptions)+'</select><input id="rfqBrandCustom" placeholder="Atau ketik pilihan lain..."></div><div class="field"><label id="rfqModelLabel">JENIS UNIT / MODEL</label><select id="rfqModelSelect">'+ahCatalogOptionMarkup(catalogConfig.equipment.modelOptions)+'</select><input id="rfqModelCustom" placeholder="Atau ketik spesifikasi lain..."></div><div class="field"><label>JUMLAH</label><input name="quantity" type="number" min="0" step="0.01"></div><div class="field"><label>SATUAN</label><input name="unit" placeholder="unit / ton / bulan"></div><div class="field"><label>KOTA PENGIRIMAN</label><input name="delivery_city"></div><div class="field"><label>PROVINSI PENGIRIMAN</label><input name="delivery_province"></div><div class="field"><label>BATAS PENAWARAN</label><input name="deadline" type="date"></div><div class="field" style="grid-column:1/-1"><label>SPESIFIKASI KEBUTUHAN</label><input name="description" required></div><button class="btn btn-primary" type="submit">Publikasikan RFQ</button></form></div>':'')+
    (supplier?digitalUploadPanel(c):'')+'<div class="activity" style="padding:18px;margin-top:20px"><h3>Listing saya</h3>'+supplierListingsTable(myListings.data||[])+'</div>'+
    '<div class="activity" style="padding:18px;margin-top:20px"><h3>RFQ saya</h3>'+ahTable((myRfqs.data||[]).map(x=>[x.title,x.category,x.status]))+'</div>'+
    (buyer?'<div class="activity" style="padding:18px;margin-top:20px"><h3>Penawaran masuk dari supplier</h3>'+((receivedQuotes.data||[]).map(x=>'<div style="padding:12px 0;border-bottom:1px solid #e7edf3"><b>'+ahEscape(x.rfqs?.title||'RFQ')+'</b><p>'+ahEscape(x.companies?.name||'Supplier')+' · '+ahEscape(ahMoney(x.price))+' · '+ahEscape(x.lead_time_days||'—')+' hari · '+ahEscape(x.status)+'</p>'+(x.status==='submitted'&&myRfqs.data?.some(r=>r.status==='open'&&r.id===x.rfq_id)?'<button class="btn btn-outline" type="button" data-accept-quote="'+x.id+'">Pilih penawaran ini</button>':'')+'</div>').join('')||'<p>Belum ada penawaran masuk.</p>')+'</div>':'')+
    (supplier?'<div class="activity" style="padding:18px;margin-top:20px"><h3>RFQ terbuka dari buyer</h3>'+((openRfqs.data||[]).map(x=>'<form class="quoteForm" data-rfq="'+x.id+'" style="padding:12px 0;border-bottom:1px solid #e7edf3"><b>'+ahEscape(x.title)+'</b><p>'+ahEscape(x.description)+' · '+ahEscape(x.delivery_city||'')+' '+ahEscape(x.delivery_province||'')+'</p><div class="field"><label>HARGA PENAWARAN (IDR)</label><input name="price" type="number" min="0" required></div><div class="field"><label>ESTIMASI (HARI)</label><input name="lead_time_days" type="number" min="1"></div><div class="field"><label>CATATAN</label><input name="notes"></div><button class="btn btn-outline" type="submit">Kirim Penawaran</button></form>').join('')||'<p>Belum ada RFQ terbuka.</p>')+'</div>':'')+
    '<div class="activity" style="padding:18px;margin-top:20px"><h3>Penawaran saya</h3>'+ahTable((myQuotes.data||[]).map(x=>[x.rfqs?.title||x.rfq_id,ahMoney(x.price),x.status]))+'</div></div></div>';
    root.querySelector('#activeCompanySelect')?.addEventListener('change',event=>{try{localStorage.setItem('alathub_active_company_id',event.target.value)}catch(_){}loadWorkspace();});
    root.querySelectorAll('[data-edit-listing]').forEach((button) => {
      button.addEventListener('click', () => {
        const listing=(myListings.data||[]).find(item=>item.id===button.dataset.editListing);
        if(listing)openEditSupplierListing(listing,c.id);
      });
    });
    root.querySelectorAll('[data-archive-listing]').forEach((button) => {
      button.addEventListener('click', () => {
        archiveSupplierListing(button.dataset.archiveListing, c.id, button);
      });
    });
    root.querySelector('#companyProfileForm')?.addEventListener('submit',saveCompanyProfile);
    const verificationForm=root.querySelector('#verificationDocumentForm');
    verificationForm?.addEventListener('submit',uploadSupplierVerificationDocument);
    if(supplier)loadSupplierVerificationDocuments(root,c.id);
    const listingForm=root.querySelector('#listingForm');
    if(listingForm){
      const category=listingForm.querySelector('#listingCategory'),brandSelect=listingForm.querySelector('#listingBrandSelect'),modelSelect=listingForm.querySelector('#listingModelSelect');
      const brandCustom=listingForm.querySelector('#listingBrandCustom'),modelCustom=listingForm.querySelector('#listingModelCustom');
      const sparePartFields=listingForm.querySelector('#listingSparePartFields');
      const refreshListingChoices=()=>{
        if(sparePartFields)sparePartFields.style.display=category.value==='Spare Part'?'block':'none';
        const cfg=ahSupplierCategoryConfig(category.value);
        brandSelect.innerHTML=ahCatalogOptionMarkup(cfg.brandOptions);
        modelSelect.innerHTML=ahCatalogOptionMarkup(cfg.modelOptions);
        listingForm.querySelector('#listingBrandLabel').textContent=category.value==='Komoditas'?'KOMODITAS / MATERIAL':category.value==='Jasa Bisnis'?'JENIS LAYANAN':'MEREK / PRODUSEN';
        listingForm.querySelector('#listingModelLabel').textContent=category.value==='Komoditas'?'GRADE / BENTUK':category.value==='Jasa Bisnis'?'SKEMA / SPESIALISASI':'JENIS UNIT / MODEL';
        brandCustom.placeholder=category.value==='Komoditas'?'Atau ketik komoditas lain...':category.value==='Jasa Bisnis'?'Atau ketik jenis jasa lain...':'Atau ketik merek lain...';
        modelCustom.placeholder=category.value==='Komoditas'?'Atau ketik grade / kualitas lain...':category.value==='Jasa Bisnis'?'Atau ketik spesialisasi lain...':'Atau ketik model / spesifikasi lain...';
      };
      const photoInput=listingForm.querySelector('[name="listing_photos"]'),photoPreview=listingForm.querySelector('#listingPhotoPreview');
      photoInput?.addEventListener('change',()=>{
        const files=Array.from(photoInput.files||[]);
        if(photoPreview)photoPreview.innerHTML=files.slice(0,8).map(file=>'<div class="photo-preview-item"><img src="'+URL.createObjectURL(file)+'" alt="Pratinjau foto"><span>'+ahEscape(file.name)+'</span></div>').join('');
      });
      category.addEventListener('change',refreshListingChoices);
      listingForm.addEventListener('submit',()=>{
        if(category.value==='Spare Part'){const details=[['Part Number',listingForm.querySelector('#listingPartNumber')?.value],['Keaslian',listingForm.querySelector('#listingAuthenticity')?.value],['Persamaan / substitusi',listingForm.querySelector('#listingEquivalent')?.value]].filter(x=>x[1]?.trim()).map(x=>x[0]+': '+x[1].trim()).join(' | ');const description=listingForm.querySelector('[name="description"]');if(details)description.value=(description.value.trim()?description.value.trim()+' | ':'')+details;}
        listingForm.querySelector('#listingBrandValue').value=brandCustom.value.trim()||(brandSelect.value==='__custom__'?'':brandSelect.value);
        listingForm.querySelector('#listingModelValue').value=modelCustom.value.trim()||(modelSelect.value==='__custom__'?'':modelSelect.value);
      });
    }
    listingForm?.addEventListener('submit',createListing);
    const digitalForm=root.querySelector('#digitalProductForm');digitalForm?.addEventListener('submit',createDigitalProduct);if(supplier)loadDigitalSellerStatus(root.querySelector('#digitalSellerStatus'));
    const rfqForm=root.querySelector('#rfqForm');
    if(rfqForm){
      const category=rfqForm.querySelector('#rfqCategory'),brandSelect=rfqForm.querySelector('#rfqBrandSelect'),modelSelect=rfqForm.querySelector('#rfqModelSelect');
      const brandCustom=rfqForm.querySelector('#rfqBrandCustom'),modelCustom=rfqForm.querySelector('#rfqModelCustom');
      const refreshRfqChoices=()=>{
        const cfg=ahSupplierCategoryConfig(category.value);
        brandSelect.innerHTML=ahCatalogOptionMarkup(cfg.brandOptions);
        modelSelect.innerHTML=ahCatalogOptionMarkup(cfg.modelOptions);
        rfqForm.querySelector('#rfqBrandLabel').textContent=category.value==='Komoditas'?'KOMODITAS / MATERIAL':category.value==='Jasa Bisnis'?'JENIS LAYANAN':'MEREK / PRODUSEN';
        rfqForm.querySelector('#rfqModelLabel').textContent=category.value==='Komoditas'?'GRADE / BENTUK':category.value==='Jasa Bisnis'?'SKEMA / SPESIALISASI':'JENIS UNIT / MODEL';
        brandCustom.placeholder=category.value==='Komoditas'?'Atau ketik komoditas lain...':category.value==='Jasa Bisnis'?'Atau ketik jenis jasa lain...':'Atau ketik merek lain...';
        modelCustom.placeholder=category.value==='Komoditas'?'Atau ketik grade / kualitas lain...':category.value==='Jasa Bisnis'?'Atau ketik spesialisasi lain...':'Atau ketik model / spesifikasi lain...';
      };
      category.addEventListener('change',refreshRfqChoices);
      rfqForm.addEventListener('submit',()=>{
        const brand=brandCustom.value.trim()||(brandSelect.value==='__custom__'?'':brandSelect.value);
        const model=modelCustom.value.trim()||(modelSelect.value==='__custom__'?'':modelSelect.value);
        const description=rfqForm.querySelector('[name="description"]');
        const details=[brand?'Merek / jenis: '+brand:'',model?'Model / spesifikasi: '+model:''].filter(Boolean).join(' | ');
        if(details)description.value=description.value+'\n\n'+details;
      });
    }
    rfqForm?.addEventListener('submit',createRfq);
    root.querySelectorAll('.quoteForm').forEach(form=>form.addEventListener('submit',submitQuote));
    root.querySelectorAll('[data-accept-quote]').forEach(button=>button.addEventListener('click',()=>acceptQuote(button.dataset.acceptQuote)));
  }catch(e){root.innerHTML='<div class="notice">Gagal memuat dashboard: '+ahEscape(e.message||e)+'</div>';console.error(e);}
}
function supplierListingsTable(rows){
  if(!rows.length)return '<p>Belum ada iklan yang dibuat.</p>';
  const statusLabel={draft:'Draft',published:'Terbit',archived:'Dihapus'};
  return '<div style="overflow:auto"><table><thead><tr><th>Nama iklan</th><th>Keterangan</th><th>Status</th><th>Aksi</th></tr></thead><tbody>'+rows.map(x=>'<tr><td>'+ahEscape(x.title)+'</td><td>'+ahEscape([x.category,x.listing_type==='rental'?'Rental':x.listing_type==='service'?'Jasa':'Jual',[x.brand,x.unit_type,x.unit_year].filter(Boolean).join(' · ')].filter(Boolean).join(' — '))+'</td><td>'+ahEscape(statusLabel[x.status]||x.status)+'</td><td>'+(x.status==='archived'?'<span class="muted">—</span>':'<div style="display:flex;gap:6px;flex-wrap:wrap"><button class="btn btn-outline btn-sm" type="button" data-edit-listing="'+ahEscape(x.id)+'">Modifikasi</button><button class="btn btn-outline btn-sm" type="button" data-archive-listing="'+ahEscape(x.id)+'" style="border-color:#dc6b6b;color:#b42318">Hapus</button></div>')+'</td></tr>').join('')+'</tbody></table></div>';
}
function isAlatHubDirectImageUrl(value){
  if(!value)return false;
  try{const u=new URL(value);return u.protocol==='https:'&&/\.(?:jpe?g|png|webp|gif|avif)(?:$|[?#])/i.test(u.pathname+u.search);}catch(_){return false;}
}
function closeSupplierListingEditor(){
  document.getElementById('supplierListingEditModal')?.remove();
}
function openEditSupplierListing(listing,companyId){
  if(!listing||listing.status==='archived')return;
  closeSupplierListingEditor();
  const photos=Array.isArray(listing.image_urls)?listing.image_urls.filter(Boolean):[];
  const currentImage=listing.image_url||'';
  const categoryOptions=['Alat Berat','Spare Part','Rental','Komoditas','Jasa Bisnis'];
  const modal=document.createElement('div');
  modal.id='supplierListingEditModal';
  modal.style.cssText='position:fixed;inset:0;z-index:10050;background:rgba(12,25,42,.68);display:flex;align-items:center;justify-content:center;padding:18px;overflow:auto';
  modal.innerHTML='<section style="background:#fff;color:#172b43;border-radius:16px;width:min(760px,100%);max-height:92vh;overflow:auto;padding:22px;box-shadow:0 24px 80px rgba(0,0,0,.25)"><div style="display:flex;justify-content:space-between;align-items:center;gap:12px"><div><div class="section-kicker">KELOLA IKLAN SUPPLIER</div><h2 style="margin:4px 0 14px">Modifikasi Iklan</h2></div><button type="button" class="btn btn-outline" data-close-edit aria-label="Tutup">Tutup</button></div><form id="supplierListingEditForm" class="catalog-tools" style="grid-template-columns:1fr 1fr"><div class="field" style="grid-column:1/-1"><label>NAMA PRODUK / UNIT / JASA</label><input name="title" required maxlength="180" value="'+ahEscape(listing.title||'')+'"></div><div class="field"><label>KATEGORI</label><select name="category" required>'+categoryOptions.map(x=>'<option value="'+ahEscape(x)+'"'+(listing.category===x?' selected':'')+'>'+ahEscape(x)+'</option>').join('')+'</select></div><div class="field"><label>JENIS TRANSAKSI</label><select name="listing_type" required><option value="sale"'+(listing.listing_type==='sale'?' selected':'')+'>Jual</option><option value="rental"'+(listing.listing_type==='rental'?' selected':'')+'>Rental</option><option value="service"'+(listing.listing_type==='service'?' selected':'')+'>Jasa</option></select></div><div class="field"><label>MEREK / PRODUSEN</label><input name="brand" required value="'+ahEscape(listing.brand||'')+'"></div><div class="field"><label>JENIS UNIT / MODEL</label><input name="unit_type" required value="'+ahEscape(listing.unit_type||'')+'"></div><div class="field"><label>TAHUN UNIT</label><input name="unit_year" type="number" min="1950" max="2100" value="'+ahEscape(listing.unit_year??'')+'"></div><div class="field"><label>HARGA (IDR)</label><input name="price" type="number" min="0" step="1" value="'+ahEscape(listing.price??'')+'"></div><div class="field"><label>KOTA</label><input name="location_city" required value="'+ahEscape(listing.location_city||'')+'"></div><div class="field"><label>PROVINSI</label><input name="location_province" required value="'+ahEscape(listing.location_province||'')+'"></div><div class="field" style="grid-column:1/-1"><label>DESKRIPSI</label><textarea name="description" rows="4" required style="width:100%">'+ahEscape(listing.description||'')+'</textarea></div><div class="field" style="grid-column:1/-1"><label>FOTO SAAT INI</label><div style="display:flex;gap:10px;flex-wrap:wrap">'+(photos.length?photos.map(url=>'<img src="'+ahEscape(url)+'" alt="Foto iklan" style="width:88px;height:70px;object-fit:cover;border-radius:8px">').join(''):(currentImage?'<img src="'+ahEscape(currentImage)+'" alt="Foto iklan" style="width:88px;height:70px;object-fit:cover;border-radius:8px">':'<span class="muted">Belum ada foto tersimpan.</span>'))+'</div><small>Foto lama tetap digunakan jika Anda tidak memilih foto baru.</small></div><div class="field" style="grid-column:1/-1"><label>GANTI / TAMBAH FOTO (OPSIONAL, MAKS. 8 FOTO)</label><input name="listing_photos" type="file" accept="image/jpeg,image/png,image/webp" multiple><small>JPG, PNG, WEBP · Maksimal 8 MB per foto. Jika memilih foto baru, foto baru akan menggantikan galeri lama.</small><div class="photo-upload-preview" data-edit-photo-preview></div></div><div class="field" style="grid-column:1/-1"><label>URL FOTO EKSTERNAL (OPSIONAL)</label><input name="image_url" type="url" value="'+ahEscape(!photos.length&&isAlatHubDirectImageUrl(currentImage)?currentImage:'')+'" placeholder="https://.../foto.jpg"></div><div style="grid-column:1/-1;display:flex;gap:10px;justify-content:flex-end;flex-wrap:wrap"><button type="button" class="btn btn-outline" data-close-edit>Batal</button><button type="submit" class="btn btn-primary">Simpan Perubahan</button></div></form></section>';
  document.body.appendChild(modal);
  modal.querySelectorAll('[data-close-edit]').forEach(button=>button.addEventListener('click',closeSupplierListingEditor));
  modal.addEventListener('click',event=>{if(event.target===modal)closeSupplierListingEditor();});
  const photoInput=modal.querySelector('[name="listing_photos"]');
  photoInput?.addEventListener('change',()=>{
    const files=Array.from(photoInput.files||[]);
    modal.querySelector('[data-edit-photo-preview]').innerHTML=files.slice(0,8).map(file=>'<div class="photo-preview-item"><span>'+ahEscape(file.name)+'</span></div>').join('');
  });
  modal.querySelector('#supplierListingEditForm')?.addEventListener('submit',event=>saveSupplierListingEdits(event,listing,companyId));
}
async function saveSupplierListingEdits(event,listing,companyId){
  event.preventDefault();
  const form=event.currentTarget,values=Object.fromEntries(new FormData(form).entries());
  const files=Array.from(form.querySelector('[name="listing_photos"]')?.files||[]);
  if(files.length>8){alert('Maksimal 8 foto untuk setiap iklan.');return;}
  if(files.some(file=>!['image/jpeg','image/png','image/webp'].includes(file.type)||file.size>8*1024*1024)){alert('Foto harus JPG, PNG, WEBP dan maksimal 8 MB per file.');return;}
  const externalImage=String(values.image_url||'').trim();
  if(externalImage&&!isAlatHubDirectImageUrl(externalImage)){alert('URL foto harus berupa tautan langsung HTTPS ke file JPG, PNG, WEBP, GIF, atau AVIF.');return;}
  const button=form.querySelector('button[type="submit"]');
  button.disabled=true;button.textContent='Menyimpan perubahan…';
  const uploaded=[];
  try{
    const {data:{user},error:userError}=await alathubDb.auth.getUser();
    if(userError||!user)throw new Error('Sesi login berakhir. Silakan login kembali.');
    let nextImageUrls=Array.isArray(listing.image_urls)?listing.image_urls:[];
    let nextImageUrl=listing.image_url||'';
    if(files.length){
      const newPaths=[];
      for(let i=0;i<files.length;i++){
        const file=files[i],ext=file.type==='image/png'?'png':file.type==='image/webp'?'webp':'jpg';
        const path=companyId+'/'+user.id+'/'+listing.id+'/'+String(i+1).padStart(2,'0')+'-'+crypto.randomUUID()+'.'+ext;
        const {error:uploadError}=await alathubDb.storage.from('listing-images').upload(path,file,{contentType:file.type,upsert:false});
        if(uploadError)throw uploadError;
        uploaded.push(path);newPaths.push(path);
      }
      nextImageUrls=newPaths.map(path=>alathubDb.storage.from('listing-images').getPublicUrl(path).data.publicUrl);
      nextImageUrl=nextImageUrls[0]||'';
    }else if(externalImage){
      nextImageUrl=externalImage;
      nextImageUrls=[];
    }
    const payload={
      title:String(values.title||'').trim(),category:values.category,listing_type:values.listing_type,
      brand:String(values.brand||'').trim(),unit_type:String(values.unit_type||'').trim(),
      unit_year:values.unit_year?Number(values.unit_year):null,price:values.price?Number(values.price):null,
      price_unit:'IDR',location_city:String(values.location_city||'').trim(),
      location_province:String(values.location_province||'').trim(),description:String(values.description||'').trim(),
      image_url:nextImageUrl,image_urls:nextImageUrls
    };
    if(!payload.title||!payload.brand||!payload.unit_type||!payload.location_city||!payload.location_province||!payload.description)throw new Error('Lengkapi seluruh informasi wajib sebelum menyimpan.');
    const {data,error}=await alathubDb.from('listings').update(payload).eq('id',listing.id).eq('company_id',companyId).neq('status','archived').select('id').maybeSingle();
    if(error)throw error;
    if(!data)throw new Error('Iklan tidak ditemukan atau Anda tidak memiliki izin untuk mengubahnya.');
    alert('Perubahan iklan berhasil disimpan.');
    closeSupplierListingEditor();
    await loadWorkspace();
    await loadLiveListings();
  }catch(error){
    if(uploaded.length)await alathubDb.storage.from('listing-images').remove(uploaded);
    alert('Perubahan iklan gagal disimpan: '+(error.message||error));
    button.disabled=false;button.textContent='Simpan Perubahan';
  }
}
async function archiveSupplierListing(listingId,companyId,button){
  if(!listingId||!companyId)return;
  const approved=window.confirm('Hapus iklan ini dari marketplace? Iklan akan langsung disembunyikan, tetapi riwayat transaksi dan RFQ tetap disimpan.');
  if(!approved)return;
  const original=button?.textContent;
  if(button){button.disabled=true;button.textContent='Menghapus...';}
  try{
    const {data,error}=await alathubDb.from('listings').update({status:'archived',archived_at:new Date().toISOString()}).eq('id',listingId).eq('company_id',companyId).select('id').maybeSingle();
    if(error)throw error;
    if(!data)throw new Error('Iklan tidak ditemukan atau Anda tidak memiliki izin untuk menghapusnya.');
    alert('Iklan berhasil dihapus dari marketplace. Riwayat tetap tersimpan.');
    await loadWorkspace();
    await loadLiveListings();
  }catch(error){
    alert('Iklan gagal dihapus: '+(error.message||error));
    if(button){button.disabled=false;button.textContent=original||'Hapus iklan';}
  }
}
function ahTable(rows){return rows.length?'<div style="overflow:auto"><table><thead><tr><th>Nama</th><th>Keterangan</th><th>Status</th></tr></thead><tbody>'+rows.map(r=>'<tr>'+r.map(v=>'<td>'+ahEscape(v)+'</td>').join('')+'</tr>').join('')+'</tbody></table></div>':'<p>Belum ada data.</p>'}
async function loadSupplierVerificationDocuments(root,companyId){
  const target=root.querySelector('#supplierDocumentList');if(!target)return;
  const {data,error}=await alathubDb.from('company_verification_documents').select('id,document_type,file_name,review_status,review_note,created_at').eq('company_id',companyId).order('created_at',{ascending:false});
  if(error){target.innerHTML='<div class="notice">Dokumen belum dapat dimuat: '+ahEscape(error.message)+'</div>';return;}
  const labels={nib:'NIB',npwp:'NPWP',deed:'Akta perusahaan',business_license:'Izin usaha',other:'Dokumen pendukung'};
  target.innerHTML=data?.length?'<div style="overflow:auto"><table><thead><tr><th>Dokumen</th><th>Tanggal unggah</th><th>Status pemeriksaan</th><th>Catatan Admin</th></tr></thead><tbody>'+data.map(d=>'<tr><td>'+ahEscape(labels[d.document_type]||d.document_type)+' · '+ahEscape(d.file_name)+'</td><td>'+ahEscape(new Date(d.created_at).toLocaleDateString('id-ID'))+'</td><td>'+ahEscape(d.review_status==='accepted'?'Valid':d.review_status==='rejected'?'Perlu diperbaiki':'Menunggu pemeriksaan')+'</td><td>'+ahEscape(d.review_note||'—')+'</td></tr>').join('')+'</tbody></table></div>':'<p style="font-size:12px;color:#718096">Belum ada dokumen yang diunggah.</p>';
}
async function uploadSupplierVerificationDocument(e){
  e.preventDefault();const form=e.currentTarget,file=form.querySelector('[name="document_file"]').files[0];
  if(!file)return;
  const allowed=['application/pdf','image/jpeg','image/png'];
  if(!allowed.includes(file.type)||file.size>10*1024*1024){alert('File harus PDF/JPG/PNG dan berukuran maksimal 10 MB.');return;}
  const {data:{user},error:userError}=await alathubDb.auth.getUser();
  if(userError||!user){alert('Sesi login tidak ditemukan. Silakan login kembali.');return;}
  const safeName=file.name.normalize('NFKD').replace(/[^a-zA-Z0-9._-]/g,'_').slice(-100)||'document';
  const path=alathubCompany.id+'/'+user.id+'/'+crypto.randomUUID()+'-'+safeName;
  const button=form.querySelector('button[type="submit"]');button.disabled=true;button.textContent='Mengunggah…';
  try{
    const {error:uploadError}=await alathubDb.storage.from('company-verification-documents').upload(path,file,{contentType:file.type,upsert:false});
    if(uploadError)throw uploadError;
    const {error:insertError}=await alathubDb.from('company_verification_documents').insert({company_id:alathubCompany.id,uploaded_by:user.id,document_type:form.document_type.value,file_name:file.name,storage_path:path});
    if(insertError){await alathubDb.storage.from('company-verification-documents').remove([path]);throw insertError;}
    alert('Dokumen berhasil diunggah dan masuk antrean pemeriksaan Admin.');
    form.reset();const root=document.getElementById('app');loadSupplierVerificationDocuments(root,alathubCompany.id);
  }catch(err){alert('Unggah dokumen gagal: '+(err.message||err));}
  finally{button.disabled=false;button.textContent='Unggah Dokumen';}
}
async function saveCompanyProfile(e){e.preventDefault();const f=e.currentTarget;const v=Object.fromEntries(new FormData(f).entries());const {error}=await alathubDb.from('companies').update(v).eq('id',alathubCompany.id);if(error){alert('Profil gagal disimpan: '+error.message);return}alert('Profil perusahaan diperbarui.');loadWorkspace()}
async function createListing(e){
  e.preventDefault();
  const f=e.currentTarget, files=Array.from(f.querySelector('[name="listing_photos"]')?.files||[]);
  if(files.length===0){alert('Pilih minimal satu foto JPG, PNG, atau WEBP sebelum menerbitkan listing.');return;}
  if(files.length>8){alert('Maksimal 8 foto untuk setiap listing.');return;}
  if(files.some(file=>!['image/jpeg','image/png','image/webp'].includes(file.type)||file.size>8*1024*1024)){alert('Setiap foto harus JPG, PNG, atau WEBP dan maksimal 8 MB.');return;}
  const v=Object.fromEntries(new FormData(f).entries());
  const button=f.querySelector('button[type="submit"]');button.disabled=true;button.textContent='Menyimpan listing & foto…';
  let uploaded=[];
  try{
    const {data:{user},error:userError}=await alathubDb.auth.getUser();if(userError||!user)throw new Error('Sesi login berakhir. Silakan login kembali.');
    const isVerified=alathubCompany?.verification_status==='verified';const listingStatus=isVerified?'published':'draft';
    const externalImage=String(v.image_url||'').trim();
    if(externalImage){const u=new URL(externalImage);if(u.protocol!=='https:'||!/\.(?:jpe?g|png|webp|gif|avif)(?:$|[?#])/i.test(u.pathname+u.search))throw new Error('URL foto eksternal harus berupa tautan langsung ke file gambar JPG, PNG, WEBP, GIF, atau AVIF; gunakan pilihan unggah foto jika tautannya berupa halaman website.');}
    const payload={title:String(v.title||'').trim(),category:v.category,listing_type:v.listing_type,brand:v.brand,unit_type:v.unit_type,unit_year:v.unit_year?Number(v.unit_year):null,price:v.price?Number(v.price):null,price_unit:'IDR',location_city:v.location_city,location_province:v.location_province,description:v.description,image_url:'',image_urls:[],company_id:alathubCompany.id,status:listingStatus};
    const {data:created,error:createError}=await alathubDb.from('listings').insert(payload).select('id').single();if(createError)throw createError;
    const listingId=created.id;
    for(let i=0;i<files.length;i++){
      const file=files[i],ext=file.type==='image/png'?'png':file.type==='image/webp'?'webp':'jpg';
      const path=alathubCompany.id+'/'+user.id+'/'+listingId+'/'+String(i+1).padStart(2,'0')+'-'+crypto.randomUUID()+'.'+ext;
      const {error:uploadError}=await alathubDb.storage.from('listing-images').upload(path,file,{contentType:file.type,upsert:false});if(uploadError)throw uploadError;
      uploaded.push(path);
    }
    const urls=uploaded.map(path=>alathubDb.storage.from('listing-images').getPublicUrl(path).data.publicUrl);
    const imageUrl=urls[0]||externalImage;
    const {error:updateError}=await alathubDb.from('listings').update({image_url:imageUrl,image_urls:urls}).eq('id',listingId);if(updateError)throw updateError;
    alert(isVerified?'Listing berhasil diterbitkan'+(urls.length?' dengan '+urls.length+' foto.':'.'):'Listing dan foto berhasil disimpan sebagai DRAFT. Listing akan dapat ditampilkan ke publik setelah perusahaan diverifikasi.');f.reset();loadWorkspace();
  }catch(err){
    if(uploaded.length)await alathubDb.storage.from('listing-images').remove(uploaded);
    const message=err.message||err;console.error('AlatHub listing save failed:',err);alert('Listing belum berhasil disimpan. Detail: '+message);
  }finally{button.disabled=false;button.textContent='Terbitkan Listing';}
}
async function createRfq(e){
  e.preventDefault();
  const f=e.currentTarget,button=f.querySelector('button[type="submit"]');
  if(!alathubCompany?.id){alert('Profil perusahaan Buyer belum siap. Silakan muat ulang dashboard.');return}
  const v=Object.fromEntries(new FormData(f).entries());
  const quantity=v.quantity===''?null:Number(v.quantity);
  if(quantity!==null&&(!Number.isFinite(quantity)||quantity<=0)){alert('Jumlah kebutuhan harus lebih besar dari nol.');return}
  if(v.deadline){
    const selected=new Date(v.deadline+'T00:00:00');
    const today=new Date();today.setHours(0,0,0,0);
    if(Number.isNaN(selected.getTime())||selected<today){alert('Batas penawaran tidak boleh sebelum hari ini.');return}
  }
  if(button?.disabled)return;
  const original=button?.textContent;
  if(button){button.disabled=true;button.textContent='Menerbitkan RFQ...'}
  try{
    const payload={...v,buyer_company_id:alathubCompany.id,quantity,deadline:v.deadline||null,status:'open'};
    const {error}=await alathubDb.from('rfqs').insert(payload);
    if(error)throw error;
    alert('RFQ berhasil dipublikasikan.');
    f.reset();
    await loadWorkspace();
  }catch(error){alert('RFQ gagal dibuat: '+(error.message||error))}
  finally{if(button){button.disabled=false;button.textContent=original||'Publikasikan RFQ'}}
}
async function submitQuote(e){
  e.preventDefault();
  const f=e.currentTarget,button=f.querySelector('button[type="submit"]');
  const v=Object.fromEntries(new FormData(f).entries());
  const price=Number(v.price),leadTime=v.lead_time_days===''?null:Number(v.lead_time_days);
  if(!Number.isFinite(price)||price<=0){alert('Harga penawaran harus lebih besar dari nol.');return}
  if(leadTime!==null&&(!Number.isInteger(leadTime)||leadTime<=0)){alert('Estimasi pengerjaan harus berupa jumlah hari lebih besar dari nol.');return}
  if(!alathubCompany?.id){alert('Profil perusahaan Supplier belum siap. Silakan muat ulang dashboard.');return}
  if(button?.disabled)return;
  const original=button?.textContent;
  if(button){button.disabled=true;button.textContent='Mengirim penawaran...'}
  try{
    const {error}=await alathubDb.from('rfq_quotes').insert({rfq_id:f.dataset.rfq,supplier_company_id:alathubCompany.id,price,lead_time_days:leadTime,notes:v.notes||'',status:'submitted'});
    if(error)throw error;
    alert('Penawaran berhasil dikirim.');
    f.reset();
    await loadWorkspace();
  }catch(error){alert('Penawaran gagal dikirim: '+(error.message||error))}
  finally{if(button){button.disabled=false;button.textContent=original||'Kirim Penawaran'}}
}
async function acceptQuote(quoteId){if(!confirm('Pilih penawaran ini? RFQ akan ditandai awarded dan penawaran supplier lain otomatis ditolak.'))return;const {data,error}=await alathubDb.rpc('accept_rfq_quote',{p_quote_id:quoteId});if(error){alert('Penawaran tidak dapat dipilih: '+error.message);return}if(!data?.success){alert('Penawaran belum berhasil dipilih.');return}alert('Penawaran berhasil dipilih. RFQ telah ditutup sebagai awarded dan penawaran lain ditolak.');loadWorkspace()}
async function handleAlatHubAuth(form){
  if(!alathubDb){alert('Koneksi backend belum tersedia.');return}
  const register=location.hash==='#register',email=form.querySelector('[name="email"]').value.trim().toLowerCase(),password=form.querySelector('[name="password"]').value,submit=form.querySelector('button[type="submit"]');
  const fullName=register?form.querySelector('[name="full_name"]').value.trim():'';
  const companyName=register?form.querySelector('[name="company_name"]').value.trim():'';
  const phone=register?form.querySelector('[name="phone"]').value.trim():'';
  const role=register?form.querySelector('[name="role"]').value:'';
  if(register&&(!fullName||!companyName||!phone)){alert('Nama lengkap, nama perusahaan, dan nomor telepon wajib diisi.');return}
  if(register&&!['buyer','supplier'].includes(role)){alert('Jenis akun tidak valid. Pilih Buyer atau Supplier.');return}
  if(register&&password.length<8){alert('Password minimal 8 karakter.');return}
  if(submit.disabled)return;
  submit.disabled=true;submit.textContent='Memproses...';
  try{
    if(register){
      const {data,error}=await alathubDb.auth.signUp({email,password,options:{emailRedirectTo:location.origin+location.pathname+'#login',data:{full_name:fullName,company_name:companyName,phone,role}}});
      if(error)throw error;
      alert(data.session?'Akun berhasil dibuat. Silakan masuk.':'Pendaftaran berhasil. Silakan verifikasi email sebelum login.');
      location.hash='#login';
    }else{
      const {error}=await alathubDb.auth.signInWithPassword({email,password});if(error)throw error;
      alert('Login berhasil.');location.hash='#dashboard';
    }
  }catch(err){alert('Autentikasi gagal: '+(err.message||err))}
  finally{submit.disabled=false;submit.textContent=register?'Buat Akun':'Masuk'}
}
function render(){
  let key=location.hash.slice(1)||'home';
  if(Object.keys(catKey).includes(key))liveCatalogItems=null;
  const isListingDetail=key.startsWith('listing/');
  const listingId=isListingDetail?decodeURIComponent(key.slice(8)):'';
  let html=isListingDetail?listingDetailPage():key==='home'?hero():Object.keys(catKey).includes(key)?catalog(key):key==='login'?auth(false):key==='register'?auth(true):key==='dashboard'?dashboard():key==='digital'?digitalMarketplacePage():hero();
  app.innerHTML=html;
  document.querySelectorAll('[data-nav]').forEach(a=>a.classList.toggle('active',a.dataset.nav===key));
  document.getElementById('mainNav').classList.remove('open');document.getElementById('menuToggle').setAttribute('aria-expanded','false');
  window.scrollTo(0,0);
  const form=document.getElementById('heroSearch');
  if(form){
    const category=form.querySelector('#heroCategory'),brand=form.querySelector('#heroBrand'),model=form.querySelector('#heroModel');
    const refreshHeroChoices=()=>{
      const cfg=category.value?ahSupplierCategoryConfig(category.value):null;
      const brands=cfg?cfg.brandOptions:[...new Set(Object.values(catalogConfig).flatMap(x=>x.brandOptions))];
      const models=cfg?cfg.modelOptions:[...new Set(Object.values(catalogConfig).flatMap(x=>x.modelOptions))];
      brand.innerHTML='<option value="">Semua</option>'+brands.map(x=>'<option>'+ahEscape(x)+'</option>').join('');
      model.innerHTML='<option value="">Semua</option>'+models.map(x=>'<option>'+ahEscape(x)+'</option>').join('');
    };
    category.addEventListener('change',refreshHeroChoices);
    form.addEventListener('submit',e=>{
      e.preventDefault();const nearby=form.loc.value==='Lokasi terdekat';
      const go=()=>{
        const selectedBrand=form.brandCustom.value.trim()||form.brand.value,selectedModel=form.modelCustom.value.trim()||form.model.value;const inferredCategory=Object.keys(catalogConfig).find(k=>catalogConfig[k].brandOptions.includes(selectedBrand)||catalogConfig[k].modelOptions.includes(selectedModel));const targetCategory=form.cat.value||catKey[inferredCategory]||'Alat Berat';location.hash=Object.keys(catKey).find(k=>catKey[k]===targetCategory)||'equipment';
        setTimeout(()=>{
          const q=document.getElementById('qFilter'),l=document.getElementById('locFilter'),b=document.getElementById('brandFilter'),bc=document.getElementById('brandCustom'),m=document.getElementById('modelFilter'),mc=document.getElementById('modelCustom'),y=document.getElementById('yearFilter'),t=document.getElementById('typeFilter');
          if(q)q.value=form.q.value;if(l)l.value=nearby?'':form.loc.value;
          if(b)b.value=form.brand.value;if(bc)bc.value=form.brandCustom.value;
          if(m)m.value=form.model.value;if(mc)mc.value=form.modelCustom.value;
          if(y)y.value=form.year.value;if(t)t.value=form.type.value;
          applyCatalogFilters();
          if(nearby&&userPosition)document.getElementById('count').textContent+=' · lokasi supplier belum memiliki koordinat akurat';
        },0)
      };
      if(nearby)locateUser(go);else go();
    });
  }
  document.getElementById('nearbySearch')?.addEventListener('click',()=>locateUser(()=>{document.getElementById('locFilter').value='';applyCatalogFilters();if(liveCatalogItems)document.getElementById('count').textContent+=' · lokasi supplier belum memiliki koordinat'}));
  ['qFilter','locFilter','detailFilter','brandFilter','brandCustom','modelFilter','modelCustom','yearFilter','typeFilter','partNumberFilter','authenticityFilter','equivalentFilter'].forEach(id=>{const el=document.getElementById(id);el?.addEventListener(el.tagName==='SELECT'?'change':'input',applyCatalogFilters)});
  if(isListingDetail)setTimeout(()=>loadListingDetail(listingId),0);
  if(key==='dashboard')setTimeout(loadWorkspace,0);
  if(key==='digital')setTimeout(loadDigitalMarketplace,0);
  if(key==='digital')setTimeout(loadMyDigitalOrders,0);
}
document.getElementById('menuToggle')?.addEventListener('click',()=>{const nav=document.getElementById('mainNav');if(!nav)return;const open=nav.classList.toggle('open');document.getElementById('menuToggle')?.setAttribute('aria-expanded',String(open))});
document.addEventListener('submit',e=>{if(e.target?.id==='authForm'){e.preventDefault();handleAlatHubAuth(e.target)}});
document.addEventListener('click',e=>{
  const buy=e.target.closest('[data-digital-buy]');if(buy){e.preventDefault();createDigitalCheckout(buy.dataset.digitalBuy);return;}
  const download=e.target.closest('[data-digital-download]');if(download){e.preventDefault();downloadDigitalOrder(download.dataset.digitalDownload);}
});
window.addEventListener('hashchange',()=>{render();refreshSessionUI();loadLiveListings();});
if(alathubDb)alathubDb.auth.onAuthStateChange(()=>{refreshSessionUI();if(location.hash==='#dashboard')loadWorkspace()});
render();
setTimeout(()=>{refreshSessionUI();loadLiveListings();},0);

async function refreshSessionUI(){
  if(!alathubDb)return;
  const {data:{user},error}=await alathubDb.auth.getUser();
  const actions=document.querySelector('.header-actions');if(!actions)return;
  if(error||!user){
    actions.innerHTML='<a class="signin" href="#login">Masuk</a><a class="btn btn-primary btn-sm" href="#register">Daftar Gratis</a>';
    return;
  }
  actions.innerHTML='<a class="signin" href="#dashboard">Akun Saya</a><button class="btn btn-outline btn-sm" id="logoutButton" type="button">Keluar</button>';
  document.getElementById('logoutButton')?.addEventListener('click',async()=>{
    const {error:signOutError}=await alathubDb.auth.signOut();
    if(signOutError){alert('Gagal keluar: '+signOutError.message);return}
    location.hash='#home';render();refreshSessionUI();
  });
}
