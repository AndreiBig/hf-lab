# HF Lab — testare modele Hugging Face (Dell T7910)

Interfață web locală (Gradio) în care:

1. **Cont** – te conectezi opțional cu un token Hugging Face (pentru modele gated/private).
2. **Caută & descarcă** – categorii rapide (Coding, Chat, Generare imagini…), coloane cu data adăugării și mărimea de descărcat, filtru după mărime (inclusiv „încape în placa video / RAM”); descărcare în fundal cu bară 0–100%, ⏹️ Stop și ▶️ Resume (continuă de unde a rămas); cauți modele după nume/task, vezi fișierele și mărimea, descarci tot repo-ul sau doar cuantizarea GGUF dorită.
3. **Modele locale** – vezi/ștergi ce ai descărcat (folderul `models/`).
4. **Testare** – încarci un model pe GPU/CPU și îl testezi:
   - chat cu streaming pentru LLM-uri (Transformers sau GGUF prin llama.cpp), cu tokeni/s și timpul până la primul token;
   - clasificare text, NER, fill-mask, rezumare, traducere, embeddings/similaritate, zero-shot;
   - clasificare imagini, detecție obiecte, descriere imagini;
   - transcriere audio (Whisper), clasificare audio.
   - generare de imagini (modele diffusers, ex. `stabilityai/sd-turbo`); imaginile se salvează în `outputs/`.
5. **Benchmark** – prompt fix, compari viteza între modele/setări, export CSV.
6. **Sistem** – CPU-uri, RAM, GPU, VRAM, versiuni.

## Aplicațiile Hugging Face (llama.cpp, LM Studio, Ollama, vLLM, Jan…)

- **Caută & descarcă → „Aplicație”**: filtrează modelele compatibile cu o aplicație (același filtru ca pe huggingface.co).
- **Detaliile unui model** arată secțiunea „🔌 Folosește în aplicații”: linkuri care deschid modelul direct în
  LM Studio / Jan / Unsloth / Atomic Chat și comenzile gata făcute pentru llama.cpp, Ollama, vLLM, SGLang,
  Docker Model Runner, Lemonade, Pi, Hermes Agent, OpenClaw. Draw Things, DiffusionBee, JoyFusion, MLX LM
  și Llama sunt marcate „doar macOS”.
- **📤 Trimite**: pune GGUF-ul ales direct în Ollama (`ollama pull`) sau Docker Model Runner.
- **Interfețe → Servere**: detectează ce aplicații rulează și conectează HF Lab la API-ul lor (compatibil OpenAI);
  chat-ul și benchmark-ul merg apoi prin aplicația aleasă, ca să compari viteza între ele.
  Ollama respectă `OLLAMA_HOST`.

- **💽 Modele de pe HDD extern** (📦 Modele locale): alegi discul, intri în foldere și vezi modelele găsite (GGUF, Transformers, Diffusers) cu mărime, vision (mmproj), dacă încap în memorie și timpul estimat de încărcare. Modelul ales merge în 🧪 Testare sau pornește direct cu llama.cpp pe placa video (cu `--mmproj` automat). „📚 Salvează ca bibliotecă” face ca modelele din acel folder să apară mereu în listele din Testare și Servere (salvat în `hflab_config.json`; un HDD deconectat e ignorat).
- **Descarcă în…** (🔎 Caută & descarcă): alegi unde merge descărcarea: `models/` sau un folder de pe HDD (ex. `HDD_Extern/modele/mici`). Se verifică spațiul liber înainte, Stop/Resume merg la fel, iar ultima alegere e ținută minte. Un folder nou ales aici devine automat bibliotecă.
- **🗑️ Șterge de pe disc** (secțiunea HDD): șterge definitiv modelul ales, cu confirmare (a doua apăsare în 15 s). Dacă modelul e singur în folderul lui, se șterge tot folderul; altfel doar fișierele lui GGUF. Merge doar pe discuri externe / biblioteci și refuză să șteargă un disc sau o bibliotecă întreagă.
- Coloana **librărie** din căutare arată și formatul real al fișierelor (ex. `strata + gguf`) când autorul n-a declarat o librărie; formatele proprii (ex. `.strata`) sunt semnalate în Detalii.
- **🧩 Instalează / dezinstalează aplicații** (tot în Interfețe → Servere): instalare, dezinstalare, pornire și oprire
  pentru llama.cpp, Ollama, LM Studio, Jan, vLLM, SGLang, Docker Model Runner, Lemonade, Hermes Agent, Pi, OpenClaw.
  Cele „fără parolă” merg în `~/.local/share/hflab/apps`; Ollama și Docker Model Runner cer parola de
  administrator într-o fereastră a sistemului (pkexec). Dezinstalarea cere confirmare (două apăsări).

Definițiile aplicațiilor sunt în `hf_apps.py`, managerul în `app_manager.py` (după `local-apps.ts` din huggingface.js).

### Strata (modele MoE foarte mari)

[Strata](https://github.com/Niko1221/Strata) (MIT) rulează modele „mixture of experts” mari împărțindu-le între
placă, RAM și SSD. În **Interfețe → Servere → Manager de aplicații**: bifează *Strata*, **Instalează** (instalatorul oficial,
doar în `~/.local`, cu suma de control verificată), apoi alege la „Model pentru server” un model **⚡ Strata** și
**Pornește**. Prima pornire descarcă motorul și modelul. API-ul OpenAI e pe `http://127.0.0.1:8180/v1`
(8080 rămâne al llama.cpp), deci modelul apare în Testare, Compară și Dialog AI.

| Model | Descărcare | Pentru |
| --- | ---: | --- |
| Inkling-2-Mini SQ-10 | 11.7 GB | laptop (placă 8 GB + RAM) |
| Inkling-2-Mini SQ-15 | 15.5 GB | P5000 16 GB |
| Qwen3.6-35B-A3B UD-Q4_K_XL | 22.9 GB | 32+ GB RAM |
| Qwen3.8-Flash-Next Q2_0 / IQ3_S | 67.6 / 88.8 GB | Dell (256 GB RAM) |

Pe Quadro P5000 (Pascal) Strata merge pe ruta *experimentală* a proiectului (motorul CUDA 12).

## Interfețe și golirea memoriei

**Interfețe**: alegi Open WebUI, Ollama, llama.cpp, Strata, Unsloth, LM Studio, vLLM etc. (cu starea
serverului pe card). „Modele instalate” arată apoi doar modelele pe care le poate rula, iar „Caută modele” se
filtrează la fel; „Arată toate” scoate filtrul. Interfețele care lipsesc (Strata, Unsloth, LM Studio, Jan, vLLM etc.)
se instalează de pe card, cu progres și anulare. Tot pe card:

- **Pornește / Oprește / Deschide în chat**, cu alegerea modelului (reținută între reporniri).
- **Actualizează la …** apare doar când există o versiune mai nouă decât cea instalată (verificare la 6 ore).
  Dacă versiunea nouă de Strata, llama.cpp sau Unsloth nu pornește, rămâne activă cea veche; la Strata poți și reveni
  manual, cu „Revino la …”.
- **Verificarea memoriei**: dacă modelul nu are loc, cardul spune ce ocupă placa și oferă „Golește și pornește”.
- **Viteza** măsurată la ultimul răspuns sau benchmark pe interfața respectivă (tok/s).
- **Dezinstalează**: scoate aplicația după confirmare; modelele, conturile și conversațiile rămân.
- **Strata și Unsloth, din „Modele instalate”**: cardul arată când modelul se încarcă și când răspunde, cu „Chat”
  (în HF Lab), link spre pagina proprie a interfeței și „Oprește”.
- **Pagina Unsloth** (chat și antrenare în browser, `http://127.0.0.1:8890`): prima pornire descarcă ~0,5 GB de
  pachete, într-un mediu alăturat (`~/.local/share/hflab/apps/unsloth-studio/`), fără să atingă mediul de antrenare.
  La prima deschidere îți alegi o parolă locală. Pornită de aici, pagina nu poate rula cod sau căuta pe internet.
  Unsloth cere loc pe placă peste mărimea modelului (~2 GB). Nu merge pe Quadro P5000.
- **Recomandat aici**: modelul potrivit pentru placa și memoria calculatorului, cu descărcare de pe card.
- **Open WebUI** se instalează prin Docker, în containerul `hflab-open-webui`, accesibil doar de pe acest calculator
  (`127.0.0.1`). Conturile și conversațiile stau în volumul Docker cu același nume și rămân la actualizare. Dacă
  Ollama ascultă doar pe `127.0.0.1`, containerul ajunge la el prin legătura HF Lab, deci cât timp HF Lab e pornit.

**Modele instalate → Curățenie pe disc** arată cât ocupă fiecare model din HF Lab, Ollama, Strata și de pe HDD-ul extern,
dublurile și data ultimei folosiri (înregistrată de la această versiune încolo). Ștergerea e definitivă, câte un model,
după confirmare; modelele încărcate nu se șterg. Butonul **În Ollama** de pe un model GGUF îl copiază în Ollama.

**Dashboard → Golește modelul** scoate din memorie modelele din Testare, Comparație, Dialog AI, Ollama și Strata
(fișierele rămân pe disc; Strata trebuie pornită din nou, Ollama reîncarcă singur la prima folosire).

## Reglaj automat (llama.cpp)

**Testare → Context și resurse → Reglează automat modelul ales**: pornește modelul cu câteva setări și măsoară viteza. Dacă
încape pe placă, caută cel mai mare context fără pierdere de viteză; dacă nu, încearcă numărul de fire și NUMA. Rezultatul e
reținut pentru fiecare model și calculator (profilul „Reglat automat”). Golește întâi memoria și poate fi oprit oricând.

## Testare, comparații și benchmark

- **Bara de stare** (sus, pe toate paginile): modelul încărcat, memoria plăcii video și RAM, descărcarea în curs
  și modelele pe care Ollama le ține în memorie (ocupă placa video ~5 minute după ultima folosire).
- **📦 Modele → Model**: alegi un model și apeși **🧪 Testează** (se încarcă direct), **⏱️ Benchmark** sau
  **⚖️ Compară**. Lângă fiecare model: mărimea și 🟢 încape pe placă · 🟡 placă + RAM · 🔴 prea mare.
- După o descărcare apare **🧪 Testează acum modelul descărcat**.
- Setările (context, straturi, memorie context, ajutător, filtre de căutare, ultimul model) rămân după repornire.

- **🧪 Testare → Motor GGUF**: implicit **🦙 llama.cpp pe placa video**, instalat singur prima dată. Pe plăci NVIDIA
  se ia varianta **CUDA** (~680 MB, include bibliotecile CUDA; nu trebuie instalat CUDA în sistem), altfel Vulkan
  sau CPU. Varianta se poate alege în Interfețe → Servere; pentru Quadro vechi (sub RTX 20xx) alegeți CUDA 12.8.
  Merge cu arhitecturile noi (Gemma 4, Qwen4…) și cu imagini. Alternativ: motorul încorporat (doar CPU).
- **Setări avansate**: context (0 = automat), straturi pe placa video (-1 = automat), thread-uri și **NUMA**
  (pornit automat pe sisteme cu 2 procesoare, cum e T7910).
  - **Memorie pentru context**: `q8_0` (implicit) ocupă jumătate față de `f16`, practic fără pierderi, deci
    încape un context mai lung sau mai multe straturi pe placă.
  - **Model ajutător** (decodare speculativă): un model mic din **aceeași familie** propune cuvintele, iar cel mare
    le verifică. Rezultatul e identic, doar mai rapid. Exemplu măsurat: Qwen2.5-Coder 7B, 53 → 81 tok/s cu
    Qwen2.5-Coder 1.5B ca ajutător (85% acceptat). „Automat” alege cel mai mic model local din aceeași familie.
- **Chat cu imagini**: 📎 în caseta de mesaj; merge cu modelele care au proiector de imagine (`mmproj`) în folder.
  „Gândirea” modelelor care raționează apare separat, pliabilă (💭). Din „Gândire: Nu” o poți opri; unele
  modele gândesc oricum. La imagini, sunet și căutarea pe internet este mereu oprită.
- **Răspunsuri lungi**: „Tokeni noi” pornește de la 2.048 și merge până la 16.384. Când un răspuns atinge limita apare
  **Continuă răspunsul**, care scrie mai departe în același mesaj.
- **Microfon în Testare / Chat AI**. Încarcă un model cu suport audio, de exemplu Gemma 4 12B cu
  proiectorul corespunzător. Deschide HF Lab pe localhost sau HTTPS. Apasă „Înregistrează” și permite
  accesul în browser. Dacă indicatorul nu se mișcă, anulează, alege microfonul digital din listă și reia.
  Selecția se păstrează în browser. Apasă „Oprește”, ascultă previzualizarea și trimite mesajul.
  Anularea și ascunderea filei abandonează captura în curs. Verifică numerele și numele transcrise.
- **Analiză video**. Atașează un clip de până la 60 s unui model vizual. HF Lab extrage până la patru
  cadre și le numerotează în ordine. Evenimentele scurte pot lipsi. Pista audio nu este analizată.
  Conversia audio și video necesită FFmpeg și ffprobe. Atașamentele trimise sunt procesate de serverul
  selectat, care poate fi local sau la distanță.
- **Conversații salvate automat** în `chats/`: deschide, exportă în Markdown, șterge.
- **⚡ Copiază pe SSD** (secțiunea HDD): copie temporară pentru încărcare rapidă (Gemma 12B: ~3 min de pe HDD →
  ~30 s de pe SSD); **🧹** șterge copiile. **🔍 Verifică integritatea**: SHA256 din `SHA256SUMS.txt` sau de pe
  Hugging Face (pentru modelele descărcate cu HF Lab), plus antet GGUF și părți lipsă.
- **⚖️ Două modele**: aceeași întrebare la două modele (GGUF local sau din Ollama/alte servere), cu vot salvat.
- **⏱️ Benchmark**: compară mai multe modele pe rând (inclusiv timpul de încărcare), cu grafic; rezultatele rămân în
  `benchmark_results.jsonl`.
- **🎯 Test de calitate** (în Benchmark): 21 de întrebări cu răspuns cunoscut (matematică, logică, cunoștințe,
  română, respectarea instrucțiunilor, cod) notate automat. Codul generat rulează într-un mediu închis
  (bubblewrap): nu vede fișierele tale, nu are internet și are timp și memorie limitate. Dacă mediul lipsește
  (`sudo apt install bubblewrap`), întrebările de cod nu se rulează și nu intră în scor. Scorurile rămân în `quality_results.jsonl`; răspunsurile ultimului model se pot vedea.
- **Original și antrenat** (în Benchmark): un model antrenat aici și topit este comparat cu originalul lui: cât seamănă
  răspunsurile cu exemplele tale și câte întrebări generale mai știe. Rezultatul rămâne lângă model.
- **Căutare → Format**: GGUF / safetensors / MLX / ONNX / doar ce poate rula HF Lab / ascunde formatele proprii.
- **Descărcări în coadă**: ⬇️ în timpul unei descărcări adaugă modelul în coadă.
- **⬆️ Actualizează** (manager aplicații): lângă aplicație apare „⬆️ nou: …” când există o versiune nouă
  (llama.cpp, Jan); actualizarea păstrează datele și modelele.

### Asistenți, internet și documente în chat

- **Asistent** (Testare / Chat AI): alege „Programator”, „Traducător”, „Descrieri de poze” sau „Redactor”. Pentru unul al tău, potrivește
  instrucțiunile, parametrii, documentele și internetul, apoi salvează-l din „Parametrii conversației” (opțional, cu tot cu model).
- **Internet:** pe „Doar local” nu iese nimic din calculator. Pe „Pot căuta pe internet”, modelul cere singur o căutare când are nevoie;
  poți scrie și tu `caută: …`. Pe internet ajunge doar textul căutării, iar sursele apar sub răspuns.
- **Răspunde și din documente:** folosește o bază din pagina Documente, în conversația obișnuită.
- **Un document direct în conversație:** trage un PDF, un Word sau un fișier text în caseta de mesaj și întreabă. Rămâne valabil pentru
  întrebările următoare. Dacă nu încape în context, modelul primește doar părțile potrivite, iar pagina îți spune asta. Pentru multe
  documente folosește pagina Documente.
- **Dictează:** vorbești, iar textul apare în caseta de mesaj, înainte să-l trimiți. Rulează local, pe procesor, cu cel mai potrivit
  Whisper descărcat (`whisper-small` ajunge; `whisper-large-v3-turbo` greșește mai rar). Înregistrarea nu se păstrează.
- **Corecturi:** apasă creionul de lângă un răspuns greșit și scrie varianta bună. Devine exemplu de antrenare
  (`date_antrenare/din_corecturi.jsonl`), pe care îl vezi în Antrenare → „Corecturi din chat”.

- **Voce:** „Ascultă” citește ultimul răspuns în română, iar „Citește răspunsurile cu voce” (în „Parametrii conversației”) le citește
  pe toate. La prima folosire cere instalarea: circa 130 MB, într-un mediu separat (`voce/`). Rulează pe procesor, fără internet, cu
  [Piper](https://github.com/OHF-voice/piper1-gpl) (licență GPL-3.0, nu face parte din acest proiect) și vocea „Mihai”.

### Clasament, lucru în lot și coada de noapte (Teste)

- **Care model e cel mai bun pentru mine?** (Benchmark): întrebările tale, puse tuturor modelelor alese. Notele vin din cuvintele cerute
  de tine sau de la un model-arbitru și le poți schimba. Un arbitru slab notează slab: alege cel mai bun model pe care îl ai.
- **Teste de cod pe niveluri** (Benchmark): 12 sarcini Python, de la N1 (ușor) la N6 (greu), verificate cu probe ascunse într-un mediu
  închis (`bubblewrap`). Rezultatele rămân în `teste_cod.jsonl`, deci poți compara două calculatoare.
- **Ce model folosesc?** (Benchmark): modelul recomandat pentru cod, conversații și viteză, doar din testele tale. Vitezele măsurate pe
  alt calculator nu se iau în calcul.
- **Lucru în lot:** un folder cu poze sau documente și o instrucțiune; rezultatul e un tabel CSV în `loturi/`. Se salvează după fiecare
  fișier, deci poate fi oprit și continuat. Pozele cer un model care vede imagini.
- **Coada de noapte:** descărcări, teste, loturi și antrenări, una după alta, la ora aleasă. O lucrare nereușită nu le oprește pe
  celelalte, calculatorul nu intră în repaus cât așteaptă sau lucrează, iar raportul rămâne în `rapoarte/`.

## Documente, Ollama și recomandări

- **📚 Documente**: alegi un model și o bază de documente (PDF, Word, TXT, MD, HTML, CSV sau un folder întreg).
  Modelul răspunde **doar** din documente, cu sursele [1], [2]… afișate sub răspuns. Dacă nu găsește nimic
  relevant, spune „Nu găsesc această informație în documente.” fără să mai întrebe modelul (modul strict).
  Căutarea combină sensul (Ollama `bge-m3` dacă e instalat, altfel `multilingual-e5-small`) cu cuvintele exacte.
  Bazele stau în `documente/` (copii ale fișierelor + index); originalele nu sunt modificate.
  Pentru răspunsuri bune folosește un model de cel puțin 7B (cele de 1,5B mai refuză din greșeală).
- **Modelele din Ollama** apar automat în liste (🦙), prin legături în `models/_ollama/`: nu se copiază nimic și
  nu ocupă spațiu în plus. Se șterg tot din Ollama (`ollama rm`).
- **Memoria conversației în Ollama**: pornit singur, Ollama ține minte doar 4.096 de tokeni pe plăcile mici. În
  Setări, la Open WebUI, alegi cât (recomandat 16.384). Se schimbă doar parametrul `num_ctx` din fiecare model, fără
  copie și fără parolă; modelele care au deja o valoare a lor rămân neatinse. Chatul din HF Lab are setarea lui.
- **Placa video ocupată de Ollama**: la încărcare, dacă modelul nu încape, HF Lab îi cere lui Ollama să elibereze
  memoria (serviciul rămâne pornit). Se poate opri din Testare → Context și resurse; acolo e și butonul manual.
- **Profiluri** (Testare → Context și resurse): Rapid, Echilibrat, Context lung sau Personalizat.
- **Model ajutător la cerere**: „Descarcă ajutătorul potrivit” alege varianta mică din aceeași familie
  (ex. Qwen2.5-Coder 0.5B pentru Coder 7B). Dacă llama.cpp refuză perechea, modelul pornește fără ajutător.
- **Mai multe plăci video** (T7910): implicit modelul se împarte pe toate; poți alege una sau raportul (ex. `3,1`).
  Opțiunea apare doar când sunt cel puțin două plăci.
- **Recomandate pentru acest calculator** (Caută modele): modele GGUF populare de la autori de încredere, care
  încap pe placa și în memoria ta, pe categorii. Un clic deschide fișierele pentru descărcare.
- **Modele mari (MoE) pe placă + RAM**: dacă un model MoE (ex. Gemma 4 26B-A4B, Qwen3-30B-A3B, gpt-oss-120B,
  Qwen3-235B-A22B) nu încape pe placă, llama.cpp ține pe placă straturile comune și contextul, iar experții în RAM.
  HF Lab îl citește atunci complet în RAM (`--load-mode none`, mai rapid decât de pe disc) și scrie în starea
  modelului „MoE 8/128 experți activi · experții în RAM”. Profilul **Model mare** pornește și NUMA pe calculatoarele
  cu două procesoare. Pe laptop (8 GB + 31 GB): Gemma 4 26B-A4B ≈ 21 cuvinte/s.
  Recomandările au categoria **Mari (placă + RAM)**, calculată după RAM (pe Dell: până la ~235B).
- **Plăci Pascal (Quadro P5000, GTX 10xx)**: modelele transformers / diffusers rulează în fp32 (fp16 e de zeci de
  ori mai lent pe aceste plăci). llama.cpp alege singur varianta CUDA 12 (CUDA 13 nu mai suportă Pascal);
  driverul NVIDIA trebuie să fie din seria 580 (ultima pentru Pascal).
- **Chat (Testare / Chat AI)**: conversațiile se salvează în lista din stânga (căutare, redenumire, ștergere); poți
  edita un mesaj, regenera răspunsul sau opri generarea; conversațiile lungi se rezumă automat când se umple contextul.
- **Memorie** (Setări → Memorie): lucruri despre tine trimise modelului în fiecare conversație. Le scrii acolo, spui în
  chat „ține minte că…”, sau ceri modelului propuneri (Parametrii conversației) și le aprobi în Setări.
- **Open WebUI**: butonul „Open WebUI ↗” deschide instanța aleasă în Setări (găsită automat în Docker). Bifa
  „Legătură HF Lab → Open WebUI” face modelul încărcat în llama.cpp vizibil containerelor Docker (172.17.0.1:8080,
  nu rețelei). În Open WebUI, o singură dată: Admin → Settings → Connections → OpenAI API →
  `http://host.docker.internal:8080/v1`, cheie oarecare (ex. `hflab`).
- **Test de calitate**: întrebări proprii în `intrebari_calitate.json` (butonul creează un exemplu) și graficul
  calitate × viteză.

## Dialog AI (două modele vorbesc între ele)

Tabul **Dialog AI** (ultimul din meniu): alegi două modele (Ollama, modelul din Testare sau GGUF-uri locale,
pornite pe porturile 8083/8084), le dai roluri (șabloane: Profesor/Elev, Dezbatere, Interviu, Cod + recenzie,
Brainstorming sau roluri proprii) și un subiect. Vorbesc pe rând; poți interveni oricând ca moderator.

Modelele nu se schimbă singure (fișierul GGUF rămâne același). „Învățarea” se păstrează în două feluri:

- **Caiete pe roluri** (`caiete_roluri.json`): la final, fiecare model scrie ce a reținut; caietul ajunge la
  orice model pus în acel rol data viitoare. Se văd, se editează și se șterg în „Caiete pe roluri”.
- **Date de antrenare** (`date_antrenare/*.jsonl`, format `messages`): doar replicile cu 👍 — puse de tine
  sau de un model-arbitru („⚖️ Notează automat”: ≥7/10 → 👍, ≤4 → 👎). Sunt pentru antrenarea LoRA de mai târziu.

Discuțiile se salvează în `dialoguri/` și se pot exporta ca Markdown. Cu un **scop comun**, discuția se oprește singură când
modelele anunță că l-au atins (după cel puțin 4 replici); la final, arbitrul (implicit cel mai mare model pornit)
scrie un **rezumat**.

**Internet**: implicit „🔒 Doar local”. Cu „🌐 Pot căuta pe internet”, subiectul se caută o dată la început
(DuckDuckGo, fără cheie), iar modelele pot cere singure o căutare scriind `CAUTĂ: …`; tu poți căuta scriind
`caută: …` ca moderator. Rezultatele (linkuri + textul primei pagini) le văd ambele modele.

## Antrenare LoRA

Tabul **Antrenare**: alegi un model Transformers din `models/` (cu `.safetensors` și șablon de chat, nu GGUF),
datele (replicile cu 👍 din Dialog AI, sau fișiere proprii: JSONL `messages`, JSONL `instruction`/`output`, ori
TXT/CSV `întrebare<TAB>răspuns`) și cât de mult să se schimbe modelul (Ușor / Normal / Puternic).
Antrenarea rulează ca proces separat (`hflab/lora_train.py`), cu progres și grafic live; „Oprește” salvează
ce a învățat până atunci. Pe Pascal (P5000) se antrenează în fp32; pe plăci noi în bf16.

- **🧩 Topește în model** → model complet în `models/<bază>-LoRA-<nume>` (Testare, Compară, Benchmark).
- **📦 Fă GGUF** → `models/<…>-GGUF/*.gguf` pentru llama.cpp, Dialog AI și Open WebUI. La prima folosire
  descarcă scripturile de conversie llama.cpp (aceeași versiune, ~40 MB) în `~/.local/share/hflab/apps/llama.cpp/convert`.

- **⚡ Motor Unsloth** (opțional, „Unsloth: instalare” în tab): antrenare mai rapidă, pe 4 biți, deci modele
  mult mai mari pe aceeași placă (pe 8 GB: până la ~7B). Se instalează separat, în
  `~/.local/share/hflab/apps/unsloth/`, fără să atingă aplicația. Cere placă RTX 20xx sau mai nouă (CC 7.0+):
  pe Quadro P5000 (Pascal) nu merge, acolo rămâne motorul Standard.
- **🩺 Verificare automată** la final: aceleași 5 întrebări de cultură generală, înainte și după.
  Dacă modelul a uitat ceva ce știa, apare un avertisment (și ⚠️ în lista antrenărilor).
- **🎓 Antrenează din replicile bune** (Dialog AI → Date de antrenare): strânge replicile cu 👍, scoate
  duplicatele, replicile prea scurte și marcajele [GATA]/CAUTĂ:, apoi le alege în tabul Antrenare.
- **Exemple din documente** (Documente → Exemple de antrenare din documente): modelul încărcat scrie întrebări și
  răspunsuri din baza aleasă, aplicația arată cât se sprijină pe text, iar în Antrenare ajung doar cele aprobate de tine.
- **⬇️ Model de bază recomandat**: alege mărimea după placă (laptop 8 GB → Qwen2.5 1.5B; P5000 în fp32 → 1.5B).
- **Păstrează comportamentul normal** (implicit): modelul de bază răspunde întâi la ~20 de întrebări obișnuite,
  iar răspunsurile lui intră în antrenare, ca să nu repete peste tot ce a învățat.
- **⚖️ Înainte / după**: aceleași întrebări, model original vs. antrenat (și întrebări care nu ar trebui să se schimbe).
- **🦙 Trimite în Ollama**: GGUF-ul intră în Ollama ca `hflab-<nume>` (Open WebUI, Dialog AI, Compară).

Antrenările se păstrează în `antrenari/`. Atenție: cu puține exemple cu același răspuns, modelul îl repetă peste
tot (ex. își spune numele și la „cât fac 12 ori 7?”) — amestecă exemple variate.

## Mutarea pe alt calculator (Dell)

**Backup automat** (implicit săptămânal, păstrează ultimele 5): `exporturi/automate/hflab-auto-….zip`.
Se reglează tot în Setări → Export / import date. Acolo alegi și un **al doilea disc**: arhivele se copiază în
`HF Lab - copii/<numele calculatorului>/`, iar dacă discul e scos, copierea se face singură după ce îl conectezi.

**Setări → Export / import date**: o arhivă `exporturi/hflab-date-….zip` cu memoria, conversațiile, setările,
Dialog AI (discuții, caiete), datele de antrenare și antrenările LoRA (opțional și documentele, imaginile).
Fără modele și fără token-ul Hugging Face. La import, fișierele cu același nume sunt înlocuite după o copie
automată a datelor existente. De pe alt calculator, rămân neschimbate setările locale de placă, procesor și HDD-uri, iar
„Descarcă modelele care lipsesc” ia din nou modelele Hugging Face din lista arhivei.

## Structura codului

- `app.py` — pornire; `hflab/` — modulele: `core` (configurare), `account`, `search`, `downloads`, `local`, `hdd`,
  `engine` (încărcare + generare), `chat`, `compare`, `servers`, `tools` (benchmark, sistem), `quality` (test de
  calitate), `prefs` (setări păstrate, notificări), `status` (bara de stare), `ollama` (modelele și memoria lui
  Ollama), `rag` (Documente), `recommend` (recomandări), `ui` (interfața),
  `interfaces` (filtrul pe interfețe), `face_setup` și `face_run` (instalare, pornire, recomandări pe card), `loading` (bara de încărcare, golirea memoriei),
  `disk` (curățenia pe disc, copierea în Ollama), `usage` (ultima folosire, viteza pe interfață),
  `assistants`, `sources`, `corrections`, `voice`, `attach` (documente în chat) și `dictate` (chat), `sandbox` și `codetest` (testele de cod), `advice`
  (recomandări din măsurători), `gpu` (citirea plăcii), `polling`, `work`, `batch`, `ranking`, `night` și `work_ui` (lot, clasament, coadă),
  `tune` (reglaj automat), `updates` (actualizarea HF Lab), `autostart` (pornire automată), `backup` (export / import).
- `hf_apps.py` (aplicațiile HF), `app_manager.py` (instalare aplicații), `library.py` (HDD / biblioteci).
- Teste: `.venv/bin/python -m pip install -r requirements-dev.txt` apoi `.venv/bin/python -m pytest -q`
  (rapide, fără internet și fără GPU). Rulează automat pe GitHub la fiecare push și pull request.

## Instalare (pe T7910, Linux)

```bash
./install.sh
```

Detectează automat GPU-ul NVIDIA (sau instalează varianta CPU). La final arată ce merge pe calculatorul acela.
Aceeași verificare este în **Setări → Sistem → Verifică acest calculator** (cu raport de copiat) și în terminal:

```bash
.venv/bin/python -m hflab.check
```

## Pornire

```bash
./start.sh
```

Apoi deschide http://127.0.0.1:7860. Din **Setări → Pornire și versiune**:

- **Pornește automat când mă autentific**: serviciul systemd al utilizatorului `hflab.service`, fără parolă de administrator.
- **Actualizează**: ia versiunea nouă de pe GitHub și o pornește întâi separat, de probă. Dacă nu pornește, rămâne cea
  veche; altfel HF Lab repornește singur și poți reveni cu „Revino la versiunea dinainte”. Datele tale nu sunt atinse,
  iar dacă ai modificări proprii în cod, actualizarea nu începe.

Ca să-l folosești de pe alt calculator din rețea:

```bash
HFLAB_HOST=0.0.0.0 ./start.sh
```

Variabile utile: `HFLAB_MODELS=/cale/disc/mare` (unde se salvează modelele), `HFLAB_PORT`, `HF_TOKEN`.

## Sfaturi pentru T7910

- Două Xeon-uri E5 + mult RAM ⇒ **GGUF Q4_K_M** pe CPU e varianta cea mai practică pentru LLM-uri mari.
  Pune la „Thread-uri CPU” numărul de nuclee fizice.
- PyTorch pentru plăcile Maxwell/Pascal există doar în varianta `cu126` (`install.sh` o alege singur), iar 2.14 este ultima
  versiune publicată pentru ele.
  Cu altă variantă, placa apare în listă, dar niciun calcul nu merge.
- Cu un GPU Quadro mai vechi (Maxwell/Pascal) se folosește fp32, sau fp16 dacă altfel nu ar încăpea; dacă modelul nu încape în VRAM,
  Transformers mută automat o parte din model în RAM.
- Modele bune pentru primul test: `Qwen/Qwen2.5-0.5B-Instruct` (mic, rapid),
  `bartowski/Llama-3.2-3B-Instruct-GGUF` (GGUF), `openai/whisper-small` (audio),
  `distilbert/distilbert-base-uncased-finetuned-sst-2-english` (sentiment).

## Contribuie

Repo public: oricine poate propune schimbări prin pull request. Vezi [CONTRIBUTING.md](CONTRIBUTING.md).

Licență: [MIT](LICENSE).
