# HF Lab · Verificarea interfeței pe portul 7860

În Chrome, toate cele 252 de combinații au trecut verificările de navigare, aplicare a temei, culoare de accent și încadrare orizontală. Am parcurs cele 14 secțiuni cu JARVIS, FRIDAY, ULTRON, MATRIX, AURORA și NEBULA la 390, 820 și 1440 px. La 390 px am repetat verificarea cu panourile extinse.

## Interacțiuni și animații

Am testat deschiderea meniului mobil și închiderea cu Escape, cele trei preferințe, saltul la arhive, memorie și Open WebUI, filtrele bibliotecii, căutarea fără rezultate și trecerea din Dashboard la Servere. În Sistem am selectat intervalele de 30, 90 și 300 de secunde.
În Servere am deschis configurarea fiecăruia dintre cele opt servicii și am verificat numele afișat. La patru clicuri rapide consecutive, panoul s-a oprit pe ultimul serviciu selectat, Jan.

Am înregistrat animații active în fiecare secțiune și am verificat că modul Performance le suspendă. Am selectat pe rând Lyra și Milo în Chat AI și am verificat prezența animațiilor pe ambele părți în Compară modele. Verificarea automată urmărește starea animațiilor și dimensiunile elementelor. Nu măsoară fluiditatea fiecărui efect sau calitatea vizuală a fiecărui cadru.

## Teste locale

Suita pytest a trecut 80 de teste. Qwen2.5 0.5B Instruct a generat text într-o conversație cu istoric. Am verificat regenerarea și exportul Markdown. DistilBERT a clasificat text, iar SD Turbo a produs o imagine de 512 × 512 px. Aceste probe nu acoperă toate modelele instalate sau fluxurile audio și video.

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
