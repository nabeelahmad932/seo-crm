SEO CRM - Manual CRM (localhost:8787)
======================================

START KARNA (har dafa)
-----------------------
1. Is folder ko unzip karein (maslan Desktop par "seo-crm" folder).
2. START-CRM.bat par double-click karein.
3. Browser khud khul jayega: http://localhost:8787
   Agar na khule to browser mein khud likhein: http://localhost:8787
4. Ek kaali window (command prompt) khuli rahegi, wo CRM ka server hai.
   Usay band na karein jab tak CRM use kar rahe hain.

PYTHON INSTALL KARNE KI ZAROORAT NAHI
- Python CRM folder ke andar hi shamil hai (python wala folder).
- Bas START-CRM.bat double-click karein, CRM khul jayega.
- python wala folder delete na karein.

DATA KAHA SAVE HOTA HAI
-----------------------
- Sara data isi folder ki file "seo_crm.db" mein save hota hai.
- Projects, tasks, audits, keywords, backlinks, content, reports, team,
  updates aur API keys, sab isi ek file mein hain.
- BACKUP: seo_crm.db file copy karke Google Drive / USB mein rakh lein.
  CRM ke Settings page se "Download database backup" button bhi hai.
- Restore karna ho to purani seo_crm.db file is folder mein wapis rakh dein
  (CRM band karke), phir START-CRM.bat chalaye.

YAAD RAHE
---------
- PC band = CRM band. Link http://localhost:8787 sirf isi PC par khulta hai.
- Team doosre PC se ye link nahi khol sakti, sirf isi PC par chalega.
- Address hamesha yehi rahega: http://localhost:8787 (fixed hai, change nahi hoga).
- Bookmark kar lein taake roz asani se khule.

WP PASSWORDS (All Project Details)
----------------------------------
- Project mein Seller, Client, Site, Start/End date, Client email/address
  aur WP login link / ID / password save kar sakte hain.
- WP passwords sirf isi PC ki seo_crm.db file mein save hote hain.
- BACKUP file (seo_crm.db) mein passwords bhi hote hain, is liye backup
  hamesha private rakhein, kisi ko na bhejein.
- Passwords chat / WhatsApp par kabhi NA bhejein.
- Projects CSV export mein WP password shamil NAHI hota (safety ke liye).

API KEYS
--------
- API keys CRM ke Settings page mein khud dalni hain.
- Keys kisi ko chat / WhatsApp par NA bhejein. Keys sirf isi PC par save hoti hain.
- PageSpeed API key dalne ke baad Settings mein speed test chalega.
- Keyword Planner / GSC / GA4 ki direct API abhi connected nahi hai (Phase 2).
  Abhi ke liye:
  * Keywords: Keyword Planner ya Semrush se CSV export karke Keywords page
    par import karein.
  * Monthly report: GSC aur GA4 ke numbers Reports page par haath se likhein,
    baqi counts (tasks done, audits, content, backlinks) CRM khud gin lega.

ROZ KA KAAM KESAY HOGA
----------------------
1. Projects: har client ki website add karein.
2. Team: apni team add karein (SEO / Content / Development / Design).
3. Audits: project select karke "Run audit" dabayein. Report save ho jayegi,
   phir "Create tasks from issues" se saray issues tasks ban jayenge.
4. Tasks: kis ko kya kaam diya, status Pending -> In Progress -> Review -> Done.
5. Keywords / Backlinks / Content: data add ya CSV import karein.
   Backlink par "Check link" dabane se CRM check karega link abhi live hai ya nahi.
6. Reports: har month ke end par report banayein, "Export / Print" se
   client ko bhejne wali file nikaal lein.

MASLA HO TO
-----------
- "localhost:8787 nahi khul raha": check karein START-CRM.bat wali kaali
  window khuli hai ya nahi. Band ho to dobara double-click karein.
- "Port already in use" aaye to CRM pehle se chal raha hai, browser mein
  http://localhost:8787 khol lein. Do dafa start na karein.
- Data gayab lage to check karein seo_crm.db file isi folder mein hai ya nahi,
  aur aap wohi folder use kar rahe hain jahan data save kiya tha.

AUTO-UPDATE (zip bar bar download nahi karni)
----------------------------------------------
- Ye EK LAST zip hai. Isay ek dafa install kar lein.
- CRM kholein, Settings page par "Auto-update" wala hissa hai.
- Wahan "Update Manifest URL" ek dafa daal kar Save URL dabayein.
  (Update file online rakhi jayegi, hosting ya GitHub par. Us ka link
  aap ko diya jayega, bas wohi link yahan dalna hai.)
- Us ke baad jab bhi nayi change aaye:
  1. Dashboard ya Settings mein "Check for Update" dabayein.
  2. Agar naya version ho to "Update lagao" wala button aa jayega, wo dabayein.
  3. Update lag jaye to CRM ki kaali window band karke START-CRM.bat
     dobara chalaye. Nayi changes show ho jayengi.
- Update mein aap ka data (seo_crm.db - projects, tasks, reports, passwords)
  bilkul touch NAHI hota. Sirf program wali files (app.py, index.html waghera)
  change hoti hain.
- Update se pehle purani files ka backup CRM folder ke "backups" folder mein
  khud ban jata hai. Kuch masla ho to purani files wahan se wapis mil jayengi.
- Current version sidebar ke neeche aur Settings mein likha hota hai.
