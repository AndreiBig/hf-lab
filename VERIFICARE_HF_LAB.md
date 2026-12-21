# HF Lab · Verificarea interfeței pe portul 7860

În Chrome am parcurs cele 12 secțiuni cu JARVIS, FRIDAY, ULTRON, MATRIX, AURORA și NEBULA la 390, 820 și 1440 px. Am verificat selecția secțiunii, culoarea temei și depășirea lățimii disponibile. Am repetat verificarea la 390 px cu panourile extinse. Aceste măsurători nu acoperă fiecare stare vizuală posibilă.

Am testat meniul mobil inclusiv Escape, cele trei preferințe din Setări, filtrele bibliotecii, căutarea fără rezultate, accesul din Dashboard la Servere și configurarea fiecăruia dintre cele opt servere.

## Acțiuni Gradio

Testul a apelat direct acțiunile de clic în Gradio într-o copie temporară, cu date implicite și selecții goale. Am simulat căutarea, recomandările și interogarea modelelor de pe servere. Am blocat modificările serviciilor reale. „Răspuns” indică numărul corect de ieșiri, inclusiv mesaje explicative. „Validare” indică o cerere explicită de completare a datelor. Acest test nu confirmă execuția integrală a operațiunilor cu date reale sau a etapelor ulterioare clicului. Butonul Reîmprospătează din bibliotecă are două acțiuni.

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
| Modele instalate | Reîmprospătează | Răspuns |
| Modele instalate | Reîmprospătează | Răspuns |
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
| Testare / Chat AI | Conversație nouă | Răspuns |
| Testare / Chat AI | Regenerează în chat nou | Validare · Regenerarea necesită o întrebare text. |
| Testare / Chat AI | Deschide | Validare · Alege o conversație. |
| Testare / Chat AI | Export Markdown | Răspuns |
| Testare / Chat AI | Șterge | Validare · Alege conversația pe care vrei să o ștergi. |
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

## Inferență locală

Șapte modele Qwen au generat text. DistilBERT a clasificat text și SD Turbo a produs o imagine de 512 × 512 px. Aceste teste verifică funcționarea, fără evaluarea calității răspunsurilor. BAAI/bge-reranker-v2-m3 a fost omis deoarece lipsesc ponderi.

Suita pytest a trecut toate cele 49 de teste.
