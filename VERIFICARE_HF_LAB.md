# HF Lab · Verificarea interfeței pe portul 7860

În Chrome, toate cele 252 de combinații au trecut verificările de navigare, aplicare a temei, culoare de accent și încadrare orizontală. Am parcurs cele 14 secțiuni cu JARVIS, FRIDAY, ULTRON, MATRIX, AURORA și NEBULA la 390, 820 și 1440 px. La 390 px am repetat verificarea cu panourile extinse.

## Reverificare după actualizarea interfeței

Am verificat rotația globului cu mouse-ul și tastatura, oprirea animației, schimbarea temelor, extinderea Dynamic Island și navigarea la Sistem. În modul Performance, Chrome a raportat zero animații active în Setări. Am testat comenzile Ctrl + K, Enter și Escape, adăugarea și eliminarea unui favorit, deschiderea notificărilor și afișarea chatului în modul Cinema.

Am verificat deschiderea și anularea celor patru confirmări pentru modelul local, antrenare, istoricul benchmark și scoruri. Am blocat transmiterea acțiunilor distructive în această probă. Într-un director temporar am verificat că o antrenare fără configurație nu poate fi ștearsă din greșeală, că o eroare de permisiuni este raportată și că ștergerea autorizată a exemplului funcționează.

## Interacțiuni și animații

Am testat deschiderea meniului mobil și închiderea cu Escape, cele trei preferințe, saltul la arhive, memorie și Open WebUI, filtrele bibliotecii, căutarea fără rezultate și trecerea din Dashboard la Servere. În Sistem am selectat intervalele de 30, 90 și 300 de secunde.
În Servere am deschis configurarea fiecăruia dintre cele nouă servicii, inclusiv Strata și am verificat numele afișat. La patru clicuri rapide consecutive, panoul s-a oprit pe ultimul serviciu selectat, Jan.

Am înregistrat animații active în fiecare secțiune și am verificat că modul Performance le suspendă. Am selectat pe rând Lyra și Milo în Chat AI și am verificat prezența animațiilor pe ambele părți în Compară modele. Verificarea automată urmărește starea animațiilor și dimensiunile elementelor. Nu măsoară fluiditatea fiecărui efect sau calitatea vizuală a fiecărui cadru.

## Teste locale

Suita pytest a trecut 96 de teste. Într-o rundă anterioară, Qwen2.5 0.5B Instruct a generat text într-o conversație cu istoric. Am verificat regenerarea și exportul Markdown. DistilBERT a clasificat text, iar SD Turbo a produs o imagine de 512 × 512 px. Aceste probe nu acoperă toate modelele instalate.

## Audio și video în Chat AI

Am verificat încărcarea și eliminarea unui WAV și a unui MP4 în Chrome la 390, 820 și 1440 px. Am înregistrat simultan 6 secunde pe cele două intrări fizice prin PipeWire. Intrarea implicită pentru căști a furnizat liniște digitală. Microfonul digital integrat a furnizat un nivel mediu de −35,3 dB și un vârf de −9 dB. În browser am folosit separat o sursă sintetică pentru a testa comanda de înregistrare, selectorul de dispozitiv, indicatorul de nivel, anularea și respingerea unei capturi fără semnal. Am testat separat inferența prin funcția de chat, cu Gemma 4 12B Q8_0, proiectorul instalat și llama.cpp local. Am verificat și conversia istoricului prin Gradio.

- Proba fizică. Gemma 4 12B a indicat că nu detectează vorbire inteligibilă în proba microfonului digital. Transcrierea acesteia nu a furnizat text. Această probă nu a permis evaluarea preciziei pe voce reală. Am șters cele două capturi din memoria temporară. Setările audio ale sistemului au rămas neschimbate.
- Audio. Gemma 4 12B a generat text pentru WAV și pentru WebM înregistrat în Chrome. A omis cuvinte și a greșit în enumerarea numerelor. În testele anterioare, trei înregistrări sintetice în engleză au ajuns la model cu eșantioane PCM identice cu originalul. Modelul a omis cuvinte și a confundat 42 cu 24. Verifică transcrierile importante. Nu am găsit un model Whisper instalat.
- Video. Am extras patru cadre dintr-un MP4 de două secunde. După numerotarea și gruparea cadrelor, Gemma 4 12B și Strata Inkling 2 Mini SQ-10 au identificat corect roșu, roșu, albastru, albastru. Eșantionarea poate omite evenimente scurte. Pista sonoră nu este inclusă.
- Limite. Un clip sau o înregistrare de maximum 60 de secunde pe mesaj. Conversia necesită FFmpeg și ffprobe. Probele verifică analiza fișierelor, fără generare audio sau video.

## Butoane Gradio

Am identificat 109 butoane Gradio. Open WebUI este un link local care a răspuns cu HTTP 200. Butonul Reîmprospătează din Modele instalate are două acțiuni. Am invocat cele 109 acțiuni de clic dintr-o copie temporară, cu date implicite și selecții goale. Am primit 71 de răspunsuri cu numărul corect de ieșiri și 38 de mesaje de validare. Un răspuns poate fi și un mesaj explicativ.

Am simulat căutările și instalarea Unsloth în curs. Am izolat datele și am blocat acțiunile asupra serviciilor reale. Testul verifică funcțiile asociate clicurilor, fără a executa integral instalări, dezinstalări, antrenări, restaurări sau ștergeri pe datele utilizatorului. Controalele HTML personalizate sunt tratate separat în probele din browser.

| Secțiune | Buton | Rezultat |
|---|---|---|
| Dashboard | Administrează serverele | Răspuns |
| Cont | Conectează | Răspuns |
| Caută modele | Caută | Răspuns |
| Caută modele | Stop | Răspuns |
| Caută modele | Reia | Răspuns |
| Caută modele | Golește coada | Răspuns |
| Caută modele | Testează acum modelul descărcat | Răspuns |
| Caută modele | Detalii | Răspuns |
| Caută modele | Descarcă selecția | Răspuns |
| Caută modele | Trimite | Răspuns |
| Caută modele | Arată modelele potrivite pentru placa și memoria mea | Răspuns |
| Modele instalate | Testează (încarcă acum) | Validare · Alege întâi un model. |
| Modele instalate | Benchmark | Răspuns |
| Modele instalate | Compară | Răspuns |
| Modele instalate | Șterge | Răspuns |
| Modele instalate | Reîmprospătează | Răspuns / Răspuns |
| Modele instalate | Sus | Răspuns |
| Modele instalate | Scanează | Răspuns |
| Modele instalate | Folosește în Testare | Răspuns |
| Modele instalate | Pornește cu llama.cpp (GPU) | Răspuns |
| Modele instalate | Șterge de pe disc | Răspuns |
| Modele instalate | Copiază pe SSD pentru teste rapide | Răspuns |
| Modele instalate | Verifică integritatea | Răspuns |
| Modele instalate | Golește copiile de pe SSD | Răspuns |
| Modele instalate | Salvează folderul curent ca bibliotecă | Răspuns |
| Modele instalate | Scoate folderul curent din biblioteci | Răspuns |
| Testare / Chat AI | Încarcă modelul | Răspuns |
| Testare / Chat AI | Eliberează memoria | Răspuns |
| Testare / Chat AI | Actualizează | Răspuns |
| Testare / Chat AI | Descarcă ajutătorul potrivit pentru modelul ales | Răspuns |
| Testare / Chat AI | Eliberează acum placa de Ollama | Răspuns |
| Testare / Chat AI | Open WebUI ↗ | Link · HTTP 200 |
| Testare / Chat AI | Conversație nouă | Răspuns |
| Testare / Chat AI | Redenumește | Validare · Deschide întâi o conversație din listă. |
| Testare / Chat AI | Șterge | Validare · Alege conversația din listă. |
| Testare / Chat AI | Regenerează în chat nou | Validare · Regenerarea necesită o întrebare text. |
| Testare / Chat AI | Export Markdown | Răspuns |
| Testare / Chat AI | Propune ce să rețină din conversația asta | Validare · Încarcă întâi un model de chat. |
| Testare / Chat AI | Generează | Răspuns |
| Testare / Chat AI | Rulează | Răspuns |
| Compară modele | Actualizează | Răspuns |
| Compară modele | Oprește ambele | Răspuns |
| Compară modele | Încarcă ambele | Validare · Alege câte un model pentru fiecare panou. |
| Compară modele | Trimite la ambele | Validare · Scrie o întrebare pentru cele două modele. |
| Compară modele | Prefer A | Validare · Poți vota după ce ambele modele au răspuns. |
| Compară modele | Egal | Validare · Poți vota după ce ambele modele au răspuns. |
| Compară modele | Prefer B | Validare · Poți vota după ce ambele modele au răspuns. |
| Compară modele | Golește conversațiile | Răspuns |
| Documente | Încarcă | Validare · Alege un model. |
| Documente | Creează | Validare · Scrie un nume pentru bază (litere, cifre, spații). |
| Documente | Adaugă în bază | Validare · Creează sau alege întâi o bază. |
| Documente | Scoate | Validare · Alege documentul de scos. |
| Documente | Șterge toată baza | Validare · Alege baza. |
| Documente | Întreabă | Răspuns |
| Documente | Conversație nouă | Răspuns |
| Servere | Actualizează | Răspuns |
| Servere | Salvează în sesiune | Validare · Serviciu necunoscut. |
| Servere | Listează modelele | Răspuns |
| Servere | Folosește pentru testare | Răspuns |
| Servere | Instalează | Răspuns |
| Servere | Actualizează | Răspuns |
| Servere | Dezinstalează | Răspuns |
| Servere | Pornește | Răspuns |
| Servere | Oprește | Răspuns |
| Servere | Anulează acțiunea | Răspuns |
| Servere | Reîmprospătează | Răspuns |
| Benchmark | Compară modelele bifate | Răspuns |
| Benchmark | Doar modelul încărcat acum | Răspuns |
| Benchmark | Exportă CSV | Răspuns |
| Benchmark | Șterge istoricul | Răspuns |
| Benchmark | Notează modelele bifate | Răspuns |
| Benchmark | Doar modelul încărcat acum | Răspuns |
| Benchmark | Șterge scorurile | Răspuns |
| Benchmark | Creează / verifică fișierul cu întrebări proprii | Răspuns |
| Sistem | Actualizează configurația | Răspuns |
| Setări | Adaugă | Răspuns |
| Setări | Salvează modificările | Răspuns |
| Setări | Păstrează selectate | Răspuns |
| Setări | Refuză selectate | Răspuns |
| Setări | Caută din nou | Răspuns |
| Setări | Exportă | Validare · Bifează ce vrei să exporți. |
| Setări | Importă | Validare · Alege arhiva. |
| Setări | Fă backup acum | Răspuns |
| Dialog AI | Pregătește modelele | Validare · Alege ambele modele. |
| Dialog AI | Oprește modelele | Răspuns |
| Dialog AI | Start | Validare · Scrie subiectul discuției. |
| Dialog AI | Continuă | Validare · Pornește întâi o discuție. |
| Dialog AI | Oprește | Răspuns |
| Dialog AI | Trimite | Validare · Pornește întâi o discuție. |
| Dialog AI | Actualizează caietele acum | Validare · Discuția e goală. |
| Dialog AI | Rezumat | Validare · Discuția e goală. |
| Dialog AI | Notează automat | Validare · Nu e nicio discuție. |
| Dialog AI | Export Markdown | Validare · Discuția e goală. |
| Dialog AI | Deschide | Validare · Alege o discuție salvată. |
| Dialog AI | Salvează caietul | Validare · Alege un caiet. |
| Dialog AI | Actualizează | Răspuns |
| Dialog AI | Antrenează din replicile bune | Validare · Nu ai încă replici cu vot pozitiv: notează replicile bune (sau „Notează automat”). |
| Antrenare | Descarcă | Validare · Alege un model. |
| Antrenare | Importă | Validare · Alege un fișier. |
| Antrenare | Instalează Unsloth | Răspuns |
| Antrenare | Dezinstalează | Validare · Așteaptă să se termine instalarea. |
| Antrenare | Pornește antrenarea | Validare · Alege modelul de bază. |
| Antrenare | Oprește | Răspuns |
| Antrenare | Actualizează | Răspuns |
| Antrenare | Topește în model | Validare · Alege o antrenare terminată (cu adaptor salvat). |
| Antrenare | Fă GGUF | Validare · Alege o antrenare. |
| Antrenare | Trimite în Ollama | Validare · Alege o antrenare. |
| Antrenare | Șterge antrenarea | Validare · Alege o antrenare. |
| Antrenare | Compară | Validare · Alege o antrenare terminată. |

## Comenzi rapide și interacțiuni

La ultima verificare, 99 de teste automate au trecut. În Chrome am parcurs cele 14 secțiuni cu panourile extinse la 390 și 820 px. Am verificat căutarea fără diacritice, navigarea cu Enter, marcarea favoritelor, centrul de notificări, modurile Focus, Cinema și Performance, încărcarea previzualizărilor WAV și MP4 și păstrarea graficului de latență deschis după actualizare.

Graficele măsoară răspunsul API-ului la solicitarea listei de modele. Estimările de RAM sau VRAM folosesc dimensiunea modelului și o rezervă de 15%. Rezultatul poate varia cu tipul de cuantizare, contextul, memoria disponibilă și motorul de inferență. Istoricul notificărilor păstrează ultimele 40 de evenimente observate în filă și se resetează la reîncărcare.

Nu am pornit sau oprit serviciile utilizatorului pentru a verifica animațiile și nu am șters istoricul de benchmark.

## Transcriere în română

Am testat voce reală pe intrarea Digital Microphone prin PipeWire cu Whisper Base și Small pe CPU. Detectarea automată a confundat româna cu italiana într-o probă. Cu limba română selectată explicit, Small a recunoscut o parte din frază, dar a greșit două cuvinte. Filtrul a introdus o eroare suplimentară și este dezactivat implicit. În Chrome am verificat separat înregistrarea cu o sursă simulată și încărcarea modelului Small cu româna selectată.
