(() => {
  const supabaseUrl = window.ALATHUB_SUPABASE_URL;
  const supabaseKey = window.ALATHUB_SUPABASE_KEY;
  const db = window.supabase && supabaseUrl && supabaseKey ? window.supabase.createClient(supabaseUrl, supabaseKey) : null;
  const $ = (id) => document.getElementById(id);
  const state = { user: null, companies: [], selectedCompany: null, view: "queue" };
  const statusLabel = {pending:"Menunggu",verified:"Terverifikasi",rejected:"Ditolak",suspended:"Ditangguhkan"};
  const esc = (v) => String(v ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
  const date = (v) => v ? new Date(v).toLocaleString("id-ID",{dateStyle:"medium",timeStyle:"short"}) : "—";
  const status = (s) => '<span class="admin-status '+esc(s)+'">'+esc(statusLabel[s] || s)+'</span>';
  function alertBox(message){ $("adminAlert").hidden=false; $("adminAlert").textContent=message; }
  function clearAlert(){ $("adminAlert").hidden=true; $("adminAlert").textContent=""; }
  function showLogin(message=""){ $("adminLogin").hidden=false; $("adminWorkspace").hidden=true; $("adminIdentity").textContent="Akses Admin"; $("adminSignOut").hidden=true; $("loginMessage").textContent=message; $("adminBootstrap").hidden=true; }
  function showWorkspace(){ $("adminLogin").hidden=true; $("adminWorkspace").hidden=false; $("adminIdentity").textContent=state.user.email || "Admin AlatHub"; $("adminSignOut").hidden=false; }
  async function requireAdmin(){
    if(!db){showLogin("Konfigurasi Supabase belum tersedia.");return false;}
    const {data:{user},error}=await db.auth.getUser();
    if(error || !user){showLogin();return false;}
    const {data:profile,error:profileError}=await db.from("profiles").select("id,full_name,role").eq("id",user.id).maybeSingle();
    if(profileError || !profile || profile.role!=="admin"){
      showLogin("Akun ini belum memiliki hak akses Admin.");
      if(user.email?.toLowerCase()==="agusbudiantoerp@gmail.com"){
        $("adminBootstrap").hidden=false;
        $("loginMessage").textContent="Identitas email Admin utama dikenali. Pastikan email sudah dikonfirmasi, lalu aktifkan akses Admin.";
      }else{
        await db.auth.signOut();
        $("loginMessage").textContent="Akun ini tidak memiliki hak akses Admin. Hubungi pengelola AlatHub.";
      }
      return false;
    }
    state.user=user; showWorkspace(); await loadAll(); return true;
  }
  async function loadAll(){
    clearAlert();
    const {data,error}=await db.from("companies").select("id,owner_id,name,business_type,phone,city,province,address,description,verification_status,created_at,updated_at").in("business_type",["buyer","supplier","both"]).order("created_at",{ascending:false});
    if(error){alertBox("Gagal memuat perusahaan: "+error.message);return;}
    state.companies=data||[];
    $("countVerified").textContent=state.companies.filter(x=>x.verification_status==="verified").length;
    $("countPending").textContent=state.companies.filter(x=>x.verification_status==="pending").length;
    $("countRejected").textContent=state.companies.filter(x=>x.verification_status==="rejected").length;
    $("countSuspended").textContent=state.companies.filter(x=>x.verification_status==="suspended").length;
    renderCompanies(); if(state.selectedCompany) await inspectCompany(state.selectedCompany,true);
    if(state.view==="audit") await loadAudit();
    if(state.view==="digital") await loadDigitalProducts();
  }
  function companyRows(items){
    if(!items.length)return '<div class="admin-empty">Belum ada data perusahaan untuk status ini.</div>';
    return '<table class="admin-table"><thead><tr><th>Perusahaan</th><th>Lokasi</th><th>Kontak</th><th>Status</th><th>Terdaftar</th><th></th></tr></thead><tbody>'+items.map(c=>'<tr><td><div class="admin-company-name">'+esc(c.name)+'</div><div class="admin-subline">'+esc(c.business_type)+'</div></td><td>'+esc([c.city,c.province].filter(Boolean).join(", ")||"—")+'</td><td>'+esc(c.phone||"—")+'</td><td>'+status(c.verification_status)+'</td><td>'+date(c.created_at)+'</td><td><button class="admin-action" data-inspect="'+esc(c.id)+'">Periksa</button></td></tr>').join("")+'</tbody></table>';
  }
  function renderCompanies(){
    const filter=$("queueFilter").value;
    const queue=state.companies.filter(c=>filter==="all"||c.verification_status===filter);
    $("companyQueue").innerHTML=companyRows(queue);
    $("allCompanies").innerHTML=companyRows(state.companies);
  }
  async function inspectCompany(id,quiet=false){
    const c=state.companies.find(x=>x.id===id); if(!c)return;
    state.selectedCompany=id;
    const panel=$("companyInspector");panel.hidden=false;
    panel.innerHTML='<div class="admin-loading">Memuat detail perusahaan dan dokumen…</div>';
    const {data:docs,error}=await db.from("company_verification_documents").select("id,document_type,file_name,storage_path,review_status,review_note,created_at").eq("company_id",id).order("created_at",{ascending:false});
    if(error){panel.innerHTML='<div class="admin-empty">Gagal memuat dokumen: '+esc(error.message)+'</div>';return;}
    const docHtml=await Promise.all((docs||[]).map(async d=>{
      const {data:signed,error:signError}=await db.storage.from("company-verification-documents").createSignedUrl(d.storage_path,300);
      const link=!signError&&signed?.signedUrl?'<a class="admin-action" target="_blank" rel="noopener" href="'+esc(signed.signedUrl)+'">Buka dokumen</a>':'<span class="admin-subline">File tidak tersedia</span>';
      return '<div class="document-item"><div><b>'+esc(d.file_name)+'</b><small>'+esc(d.document_type.toUpperCase())+' · '+date(d.created_at)+' · '+esc(d.review_status)+(d.review_note?' · '+esc(d.review_note):'')+'</small></div><div class="document-actions">'+link+'<button class="admin-action" data-doc-review="accepted" data-document="'+esc(d.id)+'" data-company="'+esc(id)+'">Valid</button><button class="admin-action" data-doc-review="rejected" data-document="'+esc(d.id)+'" data-company="'+esc(id)+'">Tolak dokumen</button></div></div>';
    }));
    panel.innerHTML='<div class="inspector-head"><div><h3>'+esc(c.name)+'</h3><div class="admin-subline">'+esc([c.city,c.province].filter(Boolean).join(", ")||"Lokasi belum diisi")+' · '+status(c.verification_status)+'</div></div><button id="closeInspector" class="admin-action">Tutup</button></div>'+
      '<div class="inspector-grid"><div class="inspector-field"><span>JENIS PERUSAHAAN</span><b>'+esc(c.business_type)+'</b></div><div class="inspector-field"><span>TELEPON</span><b>'+esc(c.phone||"—")+'</b></div><div class="inspector-field"><span>ALAMAT</span><b>'+esc(c.address||"—")+'</b></div><div class="inspector-field"><span>TANGGAL DAFTAR</span><b>'+date(c.created_at)+'</b></div><div class="inspector-field" style="grid-column:1/-1"><span>DESKRIPSI USAHA</span><b>'+esc(c.description||"Belum ada deskripsi")+'</b></div></div>'+
      '<h3>Dokumen Legalitas ('+(docs||[]).length+')</h3><div class="document-list">'+(docHtml.length?docHtml.join(""):'<div class="admin-empty">Belum ada dokumen verifikasi yang diunggah perusahaan.</div>')+'</div>'+
      '<div class="decision-panel"><label for="decisionReason">Catatan / alasan keputusan</label><textarea id="decisionReason" placeholder="Tuliskan catatan pemeriksaan. Alasan wajib untuk penolakan atau penangguhan."></textarea><div class="decision-buttons"><button class="admin-action approve" data-decision="verified" data-company="'+esc(c.id)+'">Setujui Perusahaan</button><button class="admin-action reject" data-decision="rejected" data-company="'+esc(c.id)+'">Tolak</button><button class="admin-action suspend" data-decision="suspended" data-company="'+esc(c.id)+'">Tangguhkan</button><button class="admin-action" data-decision="pending" data-company="'+esc(c.id)+'">Kembalikan ke antrean</button></div></div>';
    $("closeInspector").addEventListener("click",()=>{panel.hidden=true;state.selectedCompany=null;});
    if(!quiet)panel.scrollIntoView({behavior:"smooth",block:"start"});
  }
  async function decide(id,nextStatus){
    const reason=$("decisionReason")?.value.trim()||"";
    if(["rejected","suspended"].includes(nextStatus)&&reason.length<5){alert("Alasan penolakan atau penangguhan minimal 5 karakter.");return;}
    const label=statusLabel[nextStatus]||nextStatus;
    if(!confirm("Konfirmasi perubahan status perusahaan menjadi: "+label+"?"))return;
    const {data,error}=await db.rpc("admin_set_company_verification_status",{p_company_id:id,p_status:nextStatus,p_reason:reason});
    if(error){alertBox("Keputusan gagal disimpan: "+error.message);return;}
    alertBox("Status perusahaan berhasil diperbarui menjadi "+label+". Keputusan sudah dicatat dalam audit log.");
    await loadAll();
  }
  async function reviewDocument(documentId,companyId,nextStatus){
    const note=prompt(nextStatus==="rejected"?"Alasan penolakan dokumen:":"Catatan pemeriksaan dokumen (opsional):","")||"";
    if(nextStatus==="rejected"&&note.trim().length<5){alert("Alasan penolakan dokumen minimal 5 karakter.");return;}
    const {error}=await db.rpc("admin_review_company_document",{p_document_id:documentId,p_review_status:nextStatus,p_review_note:note});
    if(error){alertBox("Pemeriksaan dokumen gagal: "+error.message);return;}
    alertBox("Status dokumen berhasil diperbarui dan dicatat dalam audit log.");
    await inspectCompany(companyId,true); if(state.view==="audit")await loadAudit();
  }
  async function loadDigitalProducts(){
    const target=$("digitalQueue");if(!target)return;
    target.innerHTML='<div class="admin-loading">Memuat antrean produk digital…</div>';
    const {data,error}=await db.from("digital_product_assets").select("id,company_id,storage_path,original_filename,mime_type,file_format,file_size_bytes,short_contents,review_status,review_note,created_at,listings(title,price,description),companies(name,city,province)").eq("review_status","pending").order("created_at",{ascending:true});
    if(error){target.innerHTML='<div class="admin-empty">Gagal memuat antrean: '+esc(error.message)+'</div>';return;}
    if(!data?.length){target.innerHTML='<div class="admin-empty">Tidak ada produk digital yang menunggu pemeriksaan.</div>';return;}
    const rows=await Promise.all(data.map(async x=>{
      const {data:signed,error:signError}=await db.storage.from("digital-products-private").createSignedUrl(x.storage_path,300);
      const fileLink=!signError&&signed?.signedUrl?'<a class="admin-action" target="_blank" rel="noopener" href="'+esc(signed.signedUrl)+'">Periksa file</a>':'<span class="admin-subline">File tidak tersedia</span>';
      const size=(x.file_size_bytes/1024/1024).toFixed(2)+" MB";
      return '<tr><td><b>'+esc(x.listings?.title||"Produk digital")+'</b><div class="admin-subline">'+esc(x.companies?.name||"Supplier")+' · '+esc([x.companies?.city,x.companies?.province].filter(Boolean).join(", "))+'</div><div class="admin-subline">'+esc(x.short_contents||"")+'</div></td><td>'+esc(x.original_filename)+'<div class="admin-subline">'+esc(x.file_format.toUpperCase())+' · '+size+'</div>'+fileLink+'</td><td>'+esc(x.listings?.price??"—")+'</td><td>'+date(x.created_at)+'</td><td><button class="admin-action approve" data-digital-review="approved" data-asset="'+esc(x.id)+'">Setujui & publikasikan</button> <button class="admin-action reject" data-digital-review="rejected" data-asset="'+esc(x.id)+'">Tolak</button></td></tr>';
    }));
    target.innerHTML='<table class="admin-table"><thead><tr><th>Produk & Supplier</th><th>File</th><th>Harga IDR</th><th>Dikirim</th><th>Keputusan</th></tr></thead><tbody>'+rows.join("")+'</tbody></table>';
  }
  async function reviewDigitalProduct(assetId,decision){
    const note=prompt(decision==="rejected"?"Alasan penolakan produk (wajib):":"Catatan pemeriksaan (opsional):","")||"";
    if(decision==="rejected"&&note.trim().length<5){alert("Alasan penolakan minimal 5 karakter.");return;}
    if(!confirm(decision==="approved"?"Setujui produk dan publikasikan di AlatHub Digital?":"Tolak produk digital ini?"))return;
    const {error}=await db.rpc("admin_review_digital_product",{p_asset_id:assetId,p_decision:decision,p_note:note});
    if(error){alertBox("Moderasi produk digital gagal: "+error.message);return;}
    alertBox(decision==="approved"?"Produk disetujui dan dipublikasikan.":"Produk ditolak dan tetap tidak tampil di marketplace.");
    await loadDigitalProducts();if(state.view==="audit")await loadAudit();
  }
  async function loadAudit(){
    const target=$("auditTrail");target.innerHTML='<div class="admin-loading">Memuat aktivitas AlatHub…</div>';
    const {data,error}=await db.from("admin_audit_logs").select("id,actor_id,company_id,action,previous_status,new_status,reason,created_at,metadata").order("created_at",{ascending:false}).limit(150);
    if(error){target.innerHTML='<div class="admin-empty">Gagal memuat aktivitas: '+esc(error.message)+'</div>';return;}
    if(!data?.length){target.innerHTML='<div class="admin-empty">Belum ada aktivitas yang tercatat.</div>';return;}
    const names=new Map(state.companies.map(c=>[c.id,c.name]));
    const missingCompanyIds=[...new Set((data||[]).map(x=>x.company_id).filter(Boolean))].filter(id=>!names.has(id));
    if(missingCompanyIds.length){
      const {data:extraCompanies,error:companyError}=await db.from("companies").select("id,name").in("id",missingCompanyIds);
      if(!companyError)for(const company of extraCompanies||[])names.set(company.id,company.name);
    }
    const labels={
      primary_admin_activated:"Aktivasi Admin utama",
      supplier_verification_status_changed:"Perubahan verifikasi supplier",\n      buyer_verification_status_changed:"Perubahan verifikasi buyer",
      company_document_reviewed:"Pemeriksaan dokumen perusahaan",
      digital_product_approved:"Persetujuan produk digital",
      digital_product_rejected:"Penolakan produk digital",
      rfq_created:"Buyer membuat RFQ",
      rfq_status_changed:"Perubahan status RFQ",
      rfq_quote_submitted:"Supplier mengirim penawaran",
      rfq_quote_accepted:"Buyer menerima penawaran",
      rfq_quote_status_changed:"Perubahan status penawaran"
    };
    target.innerHTML='<table class="admin-table"><thead><tr><th>Waktu</th><th>Perusahaan</th><th>Aktivitas</th><th>Detail</th><th>Alasan</th><th>Aktor ID</th></tr></thead><tbody>'+data.map(x=>{
      const detail=x.metadata?.title||x.metadata?.rfq_title||x.metadata?.company_name||x.metadata?.document_type||"—";
      const transition=x.previous_status||x.new_status?status(x.previous_status)+" → "+status(x.new_status):"";
      const price=x.metadata?.price!=null?"Rp "+Number(x.metadata.price).toLocaleString("id-ID"):"";
      const category=x.metadata?.category||"";
      const quantity=x.metadata?.quantity!=null?"Jumlah: "+Number(x.metadata.quantity).toLocaleString("id-ID")+(x.metadata?.unit?" "+x.metadata.unit:""):"";
      const delivery=[x.metadata?.delivery_city,x.metadata?.delivery_province].filter(Boolean).join(", ");
      const leadTime=x.metadata?.lead_time_days!=null?"Estimasi: "+x.metadata.lead_time_days+" hari":"";
      const extra=[category,quantity,delivery?"Kirim ke: "+delivery:"",price,leadTime].filter(Boolean).join(" · ");
      return '<tr><td>'+date(x.created_at)+'</td><td>'+esc(names.get(x.company_id)||x.metadata?.company_name||"Perusahaan")+'</td><td><b>'+esc(labels[x.action]||x.action||"Aktivitas")+'</b><div class="admin-subline">'+esc(transition)+'</div></td><td><b>'+esc(detail)+'</b><div class="admin-subline">'+esc(extra||"—")+'</div></td><td><div class="admin-audit-reason">'+esc(x.reason||"—")+'</div></td><td>'+esc(x.actor_id)+'</td></tr>';
    }).join("")+'</tbody></table>';
  }
  function setView(view){
    state.view=view;
    document.querySelectorAll(".admin-tab").forEach(b=>b.classList.toggle("active",b.dataset.view===view));
    ["queue","companies","audit","digital"].forEach(v=>$("view"+v[0].toUpperCase()+v.slice(1)).hidden=v!==view);
    if(view==="audit")loadAudit();
    if(view==="digital")loadDigitalProducts();
  }
  $("adminLoginForm").addEventListener("submit",async e=>{
    e.preventDefault();const form=e.currentTarget;const btn=form.querySelector("button[type=submit]");btn.disabled=true;btn.textContent="Memeriksa akses…";
    const {error}=await db.auth.signInWithPassword({email:form.email.value.trim(),password:form.password.value});
    btn.disabled=false;btn.textContent="Masuk ke Admin";
    if(error){$("loginMessage").textContent="Login gagal: "+error.message;return;}
    await requireAdmin();
  });
  $("claimPrimaryAdmin").addEventListener("click",async()=>{
    const button=$("claimPrimaryAdmin");button.disabled=true;button.textContent="Mengaktifkan…";
    try{
      const {data,error}=await db.rpc("alathub_claim_primary_admin");
      if(error)throw error;
      $("adminBootstrap").hidden=true;
      $("loginMessage").textContent="Admin utama berhasil diaktifkan. Membuka dashboard…";
      await requireAdmin();
    }catch(err){
      $("loginMessage").textContent="Aktivasi Admin gagal: "+(err.message||err);
    }finally{button.disabled=false;button.textContent="Aktifkan Admin Utama";}
  });
  $("adminSignOut").addEventListener("click",async()=>{await db.auth.signOut();state.user=null;state.companies=[];showLogin("Anda telah keluar dari Admin Control Center.");});
  $("refreshAdmin").addEventListener("click",loadAll);
  $("refreshDigital")?.addEventListener("click",loadDigitalProducts);
  $("queueFilter").addEventListener("change",renderCompanies);
  document.querySelectorAll(".admin-tab").forEach(b=>b.addEventListener("click",()=>setView(b.dataset.view)));
  document.addEventListener("click",e=>{
    const inspect=e.target.closest("[data-inspect]");if(inspect)inspectCompany(inspect.dataset.inspect);
    const decision=e.target.closest("[data-decision]");if(decision)decide(decision.dataset.company,decision.dataset.decision);
    const docReview=e.target.closest("[data-doc-review]");if(docReview)reviewDocument(docReview.dataset.document,docReview.dataset.company,docReview.dataset.docReview);
    const digitalReview=e.target.closest("[data-digital-review]");if(digitalReview)reviewDigitalProduct(digitalReview.dataset.asset,digitalReview.dataset.digitalReview);
  });
  if(db) db.auth.onAuthStateChange((event)=>{if(event==="SIGNED_OUT"){state.user=null;showLogin();}});
  requireAdmin();
})();