// Blåbog frontend. Loaded by index.html; kept out of the HTML so the CSP needs no 'unsafe-inline' for scripts.
{
const hsh=()=>{const r=location.hash.slice(1);try{return decodeURIComponent(r)}catch(e){return r}};
const CLASSES=["24a","24s","24x","24dem"];const T="lærer";const GROUPS=[...CLASSES,T];const gl=c=>c===T?"Lærere":c;
const HUES=[221,12,152,280,38,192,340,95];
const esc=s=>String(s??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"})[c]);
// operator/school details for the legal texts, from the JSON block in index.html (filled in by app.py from .env)
const SITE=Object.fromEntries(Object.entries(JSON.parse(document.getElementById("site").textContent)).map(([k,v])=>[k,esc(v)]));
const hue=s=>{let h=0;for(const ch of s.name)h=(h*31+ch.charCodeAt(0))%997;return HUES[h%HUES.length]};
const ini=s=>s.name.split(" ").map(p=>p[0]).slice(0,2).join("");
const av=s=>`<span class="av" style="background:hsl(${hue(s)} 55% 42%)">${esc(ini(s))}</span>`;
const fmtT=t=>new Date(t*1000).toLocaleString("da-DK",{day:"numeric",month:"long",hour:"2-digit",minute:"2-digit"});
const fmt=t=>new Date(t*1000).toLocaleDateString("da-DK",{day:"numeric",month:"long",year:"numeric"});
const first=n=>n.split(" ")[0];
const app=document.getElementById("app"),tabs=document.getElementById("tabs");
let me=null,students=[],cls="alle",q="";
async function api(path,opt={}){const r=await fetch(path,{credentials:"same-origin",...opt});if(r.status===401&&path!=="/api/login"){me=null;showLogin();throw new Error("login")}let d=null;try{d=await r.json()}catch(e){}if(!r.ok)throw new Error(d?.detail||"Noget gik galt. Prøv igen.");return d}
// the standard design ("bog") or the original one, set by theme.js
const bogD=()=>document.documentElement.dataset.design==="bog";
let redraw=null;  // draws the current list or page again after a design change; null while something is being written
document.addEventListener("designchange",()=>{if(redraw)redraw()});
const view=v=>{document.body.dataset.view=v};
const shade=s=>{let h=0;for(const ch of s.name)h=(h*31+ch.charCodeAt(0))%997;return h%5};
const isEmpty=s=>!s.chars&&!s.photos;
// one person in a list. A book: thicker the more is written, white while empty, red bookmark = you may write
function card(s,note){const [f,...l]=s.name.split(" "),t=isEmpty(s)?0:3+Math.min(9,Math.round((s.chars+s.photos*100)/120)),can=canEdit(s.id)&&s.id!==me.id;
  return `<a class="st bk s${shade(s)}${isEmpty(s)?" tom":""}${can?" can":""}" style="--t0:${t}px;--t:${t}px" href="#elev-${esc(s.id)}"><div><b>${esc(f)} <small>${esc(l.join(" "))}</small></b><span>${note}</span></div></a>`}
const bookNote=s=>s.id===me.id?"din side":canEdit(s.id)?(isEmpty(s)?"tom, du kan skrive":"du kan skrive"):isEmpty(s)?"stadig tom":"";
const byId=id=>students.find(s=>s.id===id);
async function load(){const [st,m]=await Promise.all([api("/api/students"),api("/api/me")]);students=st;me=m;if(m.version)document.querySelectorAll(".ver").forEach(v=>v.textContent="Version "+m.version);students.sort((a,b)=>a.name.localeCompare(b.name,"da"))}
const canEdit=id=>me.admin||me.can_edit.includes(id);

const STAND="28. Dezember 2026";
const LEGAL={
impressum:`<h2>Impressum und Kontakt</h2><p class="lead">Angaben gemäß § 5 DDG und § 18 Abs. 1 MStV</p>
<h3>Betreiber</h3><p>${SITE.OPERATOR_NAME}<br>${SITE.OPERATOR_STREET}<br>${SITE.OPERATOR_CITY}</p>
<h3>Kontakt</h3><p>E-Mail: ${SITE.OPERATOR_EMAIL}</p>
<h3>Verantwortlich für den Inhalt</h3><p>${SITE.OPERATOR_NAME}, Anschrift wie oben.</p>
<h3>Unabhängigkeit von der Schule</h3><p>Die Blåbog-Website ist ein eigenständiges, privates Projekt einzelner Schülerinnen und Schüler. Sie wird <b>nicht</b> von der ${SITE.SCHOOL_NAME} oder ihrem Träger betrieben, beauftragt oder geprüft. Die Schule ist für diese Website und die hier verarbeiteten Daten nicht verantwortlich. Anfragen bitte an die oben genannte E-Mail-Adresse, nicht an die Schule.</p>
<h3>Art des Angebots</h3><p>Diese Website ist ein privates, nicht kommerzielles Projekt von Schülerinnen und Schülern. Sie dient nur dazu, Texte und Fotos für das gedruckte Jahrbuch (Blåbog) zu sammeln, und ist nur mit einem persönlichen Zugangscode nutzbar.</p>
<h3>Inhalte der Nutzerinnen und Nutzer</h3><p>Für Texte und Fotos sind die jeweiligen Verfasserinnen und Verfasser verantwortlich. Das Komitee prüft alle Beiträge vor dem Druck und entfernt rechtswidrige oder verletzende Inhalte, sobald es davon erfährt. Hinweise bitte an die oben genannte E-Mail-Adresse, auf Deutsch, Dänisch oder Englisch. Entfernen wir einen Beitrag, erfährt die Verfasserin oder der Verfasser, warum.</p>`,
databeskyttelse:`<h2>Databeskyttelseserklæring</h2><p class="lead">Dansk oversættelse af Datenschutzerklärung. Ved tvivl gælder den <a href="#datenskydd">tyske version</a>. Vi indsamler kun det, blåbogen kræver, gemmer det på en lejet server i Tyskland og sletter alt senest 4 uger efter, at den trykte blåbog er udleveret.</p>
<h3>1. Ansvarlig</h3><p>Dataansvarlig efter art. 4, nr. 7, i databeskyttelsesforordningen (DSGVO/GDPR) er ${SITE.OPERATOR_NAME}, ${SITE.OPERATOR_STREET}, ${SITE.OPERATOR_CITY}, e-mail: ${SITE.OPERATOR_EMAIL}. Blåbogsudvalget hjælper med at gennemgå indholdet. Udvalgsmedlemmer med admin-adgang arbejder kun efter hans anvisninger og har tavshedspligt. Der er ikke udpeget en databeskyttelsesrådgiver, fordi vi ikke er forpligtet til det.</p><p>Siden er et selvstændigt projekt og drives ikke af ${SITE.SCHOOL_NAME}. Skolen er ikke ansvarlig for denne databehandling og får ingen data fra os.</p>
<h3>Deltagelse kun efter eget ønske</h3><p><b>Dit navn kommer først på siden, når du selv beder om en kode.</b> Koden får du ved at spørge ${SITE.OPERATOR_NAME} på Microsoft Teams. Vi bruger ingen klasselister fra skolen. Hvis du ikke beder om en kode, bliver du ikke vist her, og andre kan ikke skrive til dig her. Når du er logget ind, kan alle deltagere se dit navn, din klasse og din blåbogsside.</p>
<h3>2. Formål</h3><p>Vi behandler kun data for at indsamle, gennemgå og trykke tekster og billeder til årgangens trykte blåbog.</p>
<h3>Sådan fungerer siden</h3><p>Hver person har præcis én side med tekst og billeder. Kun dem, udvalget har givet lov, kan skrive på en side. Den tilladelse beder du om med knappen på personens side. Din egen side kan du læse, men ikke rette.</p><h3>Lærere</h3><p>Lærere kan få en kode på samme måde. De får deres egen side ligesom eleverne og kan skrive på andres sider, hvis udvalget giver lov. Lærere deltager privat, ikke på skolens vegne.</p>
<h3>3. Hvilke data vi behandler</h3><ul>
<li><b>Forespørgsel på Microsoft Teams:</b> din besked, når du beder om en kode. Den bruges kun til at sende dig koden. For selve Teams gælder de vilkår og den databeskyttelseserklæring, som I bruger Teams under. Beskederne ligger på skolens Teams-konto, og skolens administratorer kan teknisk set få adgang til dem.</li>
<li><b>Login:</b> navn, klasse og en personlig kode. Koden gemmes ikke i klartekst, kun som hash.</li>
<li><b>Indhold:</b> teksterne på siderne i de fire dele „Lidt om“, „Pinlig situation / Største bommert“, „Om ti år“ og „Citater“, hvem der sidst har rettet og hvornår, hvem der må skrive på hvilken side, og bekræftelsen af, at alle, der kan genkendes på billederne, har sagt ja.</li>
<li><b>Samtykke på papir:</b> Er du under 18, giver du samtykke til billeder også skriftligt med underskrift fra en forælder. Blanketterne opbevares aflåst og destrueres sammen med de øvrige data.</li>
<li><b>Reaktioner:</b> Når du reagerer på en side med en emoji, gemmer vi, hvem der har reageret med hvilken emoji. Det kan alle deltagere se.</li>
<li><b>Anmodninger om at skrive:</b> Når du beder om lov til at skrive på en side, gemmer vi dit navn, siden, din eventuelle besked og udvalgets svar. Det ser kun udvalget.</li>
<li><b>Meldinger:</b> Når du melder indhold, gemmer vi din besked, den side, det drejer sig om, og dit navn. Det ser kun udvalget.</li>
<li><b>Billeder:</b> de uploadede billeder. De bliver gjort mindre og gemt på ny, og derved fjernes placeringsdata (GPS) og kameradata. Vi gemmer også, hvem der har uploadet et billede og hvornår.</li>
<li><b>E-mails:</b> Når du skriver til os på adressen ovenfor, behandler vi din e-mailadresse og din besked for at kunne svare dig. Postkassen ligger hos STRATO GmbH, Otto-Ostrowski-Straße 7, 10249 Berlin, som driver den på vores vegne (art. 28 DSGVO).</li>
<li><b>Tekniske data:</b> én session-cookie (se punkt 6). For at beskytte mod gætteri af koder og mod overbelastning husker serveren IP-adressen kun i hukommelsen: ved forkerte login-forsøg i højst 10 minutter, til at tælle forespørgsler pr. minut i højst 2 minutter. Besøg på siden bliver ikke logget.</li></ul>
<h3>4. Retsgrundlag</h3><p>Behandlingen sker på grundlag af dit samtykke efter art. 6, stk. 1, litra a, DSGVO: Når du beder om en kode, giver du samtykke til, at navn og klasse gemmes til blåbogen og vises for deltagerne, og til, at personer med lov fra udvalget skriver om dig på din side, også i delene „Pinlig situation / Største bommert“ og „Citater“. Når du gemmer et indlæg, giver du samtykke til behandlingen af din tekst og dine billeder. For billeder bekræfter du, at alle, der kan genkendes, har sagt ja til at komme med i blåbogen (art. 6, stk. 1, litra a, DSGVO, § 22 KUG). Den kortvarige beskyttelse mod misbrug af login og svar på e-mails sker på grundlag af vores legitime interesse i sikker drift og i at kunne besvare henvendelser (art. 6, stk. 1, litra f, DSGVO). Alle deltagere er mindst 16 år (art. 8 DSGVO).</p>
<h3>5. Hvem der ser data</h3><p><b>Alle, der er logget ind, kan læse alle sider med tekster og billeder</b>, også den person, siden handler om. Hvem der har skrevet på en side, kan kun de skrivende på den side og udvalget se. Tidligere udgaver af en sides tekst kan kun udvalget se. Personer, der ikke er logget ind, ser intet. Til trykningen giver vi navne, klasser, tekster og billeder videre til et trykkeri, som kun må bruge dem til trykningen. Når trykkeriet er valgt, skriver vi her, hvem det er. Den trykte blåbog får årgangens elever.</p>
<h3>6. Cookies og eksternt indhold</h3><p>Vi bruger kun én teknisk nødvendig cookie („blabog_session“), så du forbliver logget ind. Den bliver ugyldig efter 30 dage, eller når du logger ud. Det kræver ikke samtykke (§ 25, stk. 2, nr. 2, TDDDG). Der er ingen analyse- eller sporingsværktøjer, ingen reklamer og intet indhold fra andre udbydere. Også skrifttyperne ligger på vores server. Hvis du vælger et design eller lys/mørk visning, gemmes dit valg kun i din egen browser (local storage), så det ser ens ud næste gang. Det sendes ikke til os og er nødvendigt for den funktion, du selv har valgt (§ 25, stk. 2, nr. 2, TDDDG).</p>
<h3>7. Opbevaring og sikkerhed</h3><p>Siden kører på en lejet server hos Hetzner Online GmbH, Industriestr. 25, 91710 Gunzenhausen, i et datacenter i Tyskland. Hetzner behandler kun data på vores vegne; der er indgået en databehandleraftale (art. 28 DSGVO). Sidens data overføres ikke til lande uden for EU. Forbindelsen er krypteret med HTTPS. En gang om ugen overføres en sikkerhedskopi til en privat computer hos den dataansvarlige i Tyskland; der gemmes højst de seneste fire kopier, og de gemmes krypteret. Kun deltagere med personlig kode har adgang, og billederne kan ikke hentes offentligt.</p>
<h3>8. Hvor længe vi gemmer</h3><p>Vi sletter alle data fuldstændigt senest 4 uger efter, at den trykte blåbog er udleveret: logins, tekster, billeder, reaktioner, anmodninger, meldinger og e-mails, også sikkerhedskopierne. Ændres eller slettes en tekst på en side, gemmes de sidste 20 tidligere udgaver, så udvalget kan hente en slettet eller ødelagt tekst tilbage. Kun udvalget kan se dem, og de slettes sammen med siden og alle andre data. Billeder fjernes af udvalget, hvis du beder om det; de slettes så straks fra serveren og forsvinder senest efter fire uger også fra sikkerhedskopierne.</p>
<h3>9. Dine rettigheder</h3><p>Du har ret til indsigt (art. 15 DSGVO), berigtigelse (art. 16), sletning (art. 17), begrænsning af behandlingen (art. 18), dataportabilitet (art. 20) og indsigelse (art. 21). Du kan til enhver tid trække dit samtykke tilbage med virkning for fremtiden (art. 7, stk. 3, DSGVO), nemmest ved at slette dine tekster på de sider, du skriver på, eller ved at skrive til os. Efter trykfristen kan en tilbagetrækning ikke ændre allerede trykte eksemplarer; dine data på serveren sletter vi alligevel. Står der en tekst på din side, som du ikke vil have der, eller er du på et billede og vil ikke være det, så sig til, så fjerner vi det. Du har også ret til at klage til en datatilsynsmyndighed (art. 77 DSGVO); den ansvarlige myndighed er Unabhängiges Landeszentrum für Datenschutz Schleswig-Holstein (ULD), Holstenstraße 98, 24103 Kiel, mail@datenschutzzentrum.de.</p>
<h3>10. Frivillighed</h3><p>Det er frivilligt at deltage. Hvis du ikke skriver noget, har det ingen ulemper for dig.</p>
<p class="note">Version: ${STAND}</p>`,
datenskydd:`<h2>Datenschutzerklärung</h2><p class="lead">Wir sammeln auf dieser Website nur, was wir für die Blåbog brauchen, speichern es auf einem gemieteten Server in Deutschland und löschen alles spätestens 4 Wochen nach Auslieferung der gedruckten Blåbog.</p>
<h3>1. Verantwortliche</h3><p>Verantwortlich im Sinne von Art. 4 Nr. 7 DSGVO ist ${SITE.OPERATOR_NAME}, ${SITE.OPERATOR_STREET}, ${SITE.OPERATOR_CITY}, E-Mail: ${SITE.OPERATOR_EMAIL}. Das Blåbog-Komitee hilft bei der Prüfung der Beiträge. Komiteemitglieder mit Admin-Zugang arbeiten nur nach seinen Weisungen und sind zur Vertraulichkeit verpflichtet. Ein Datenschutzbeauftragter ist nicht benannt, weil wir dazu nicht verpflichtet sind.</p><p>Die Website ist ein eigenständiges Projekt und wird nicht von der ${SITE.SCHOOL_NAME} betrieben. Die Schule ist nicht Verantwortliche für diese Datenverarbeitung und erhält keine Daten von uns.</p>
<h3>Teilnahme nur auf eigenen Wunsch</h3><p><b>Dein Name erscheint auf dieser Website erst, wenn du selbst einen Zugangscode anforderst.</b> Den Code bekommst du, indem du ${SITE.OPERATOR_NAME} über Microsoft Teams danach fragst. Wir übernehmen keine Klassenlisten von der Schule. Wer keinen Code anfordert, wird hier nicht angezeigt, und andere können ihm oder ihr hier nicht schreiben. Nach der Anmeldung sehen alle angemeldeten Teilnehmenden deinen Namen, deine Klasse und deine Blåbog-Seite.</p>
<h3>2. Zweck</h3><p>Wir verarbeiten Daten ausschließlich, um Texte und Fotos für das gedruckte Jahrbuch (Blåbog) des Abschlussjahrgangs zu sammeln, zu prüfen und zu drucken.</p>
<h3>So funktioniert die Seite</h3><p>Jede Person hat genau eine Blåbog-Seite mit Text und Fotos. Schreiben dürfen auf einer Seite nur die Personen, denen das Komitee das erlaubt hat. Diese Erlaubnis fragst du über den Button auf der Seite der Person an. Die eigene Seite kann man lesen, aber nicht bearbeiten.</p><h3>Lehrkräfte</h3><p>Lehrkräfte können auf demselben Weg einen Zugangscode anfordern. Sie bekommen eine eigene Seite wie die Schülerinnen und Schüler und können, wenn das Komitee es erlaubt, auf anderen Seiten schreiben. Lehrkräfte nehmen privat teil, nicht im Auftrag der Schule.</p>
<h3>3. Welche Daten wir verarbeiten</h3><ul>
<li><b>Anfrage über Microsoft Teams:</b> deine Nachricht, mit der du den Code anforderst. Sie wird nur dafür genutzt, dir den Code zu schicken. Für Teams selbst gelten die Bedingungen und die Datenschutzhinweise, unter denen ihr Teams nutzt. Die Nachrichten liegen im Teams-Konto der Schule, deren Administratoren technisch darauf zugreifen können.</li>
<li><b>Zugangsdaten:</b> Name, Klasse und ein persönlicher Zugangscode. Der Code wird nicht im Klartext gespeichert, nur als Hash.</li>
<li><b>Beiträge:</b> die Texte auf den Seiten in den vier Teilen „Lidt om“ (über die Person), „Pinlig situation / Største bommert“ (peinliche Situation, größter Patzer), „Om ti år“ (in zehn Jahren) und „Citater“ (Zitate), wer zuletzt geändert hat und wann, wer auf welcher Seite schreiben darf, sowie die Bestätigung, dass alle erkennbaren Personen auf den Fotos zugestimmt haben.</li>
<li><b>Einwilligungen auf Papier:</b> Wer unter 18 ist, gibt die Einwilligung für Fotos zusätzlich schriftlich mit Unterschrift eines Elternteils ab. Die Formulare werden verschlossen aufbewahrt und zusammen mit den übrigen Daten vernichtet.</li>
<li><b>Reaktionen:</b> Wenn du auf eine Seite mit einem Emoji reagierst, speichern wir, wer mit welchem Emoji reagiert hat. Das sehen alle angemeldeten Teilnehmenden.</li>
<li><b>Schreibanfragen:</b> Wenn du darum bittest, auf einer Seite schreiben zu dürfen, speichern wir deinen Namen, die Seite, deine optionale Nachricht und die Antwort des Komitees. Das sieht nur das Komitee.</li>
<li><b>Meldungen:</b> Wenn du einen Inhalt meldest, speichern wir deinen Hinweis, die betroffene Seite und deinen Namen. Das sieht nur das Komitee.</li>
<li><b>Fotos:</b> die hochgeladenen Bilder. Sie werden beim Hochladen verkleinert und neu gespeichert, dabei werden Standortdaten (GPS) und Kameradaten entfernt. Wir speichern auch, wer ein Foto hochgeladen hat und wann.</li>
<li><b>E-Mails:</b> Wenn du uns an die oben genannte Adresse schreibst, verarbeiten wir deine E-Mail-Adresse und deine Nachricht, um dir zu antworten. Das Postfach liegt bei der STRATO GmbH, Otto-Ostrowski-Straße 7, 10249 Berlin, die es in unserem Auftrag betreibt (Art. 28 DSGVO).</li>
<li><b>Technische Daten:</b> Ein Sitzungs-Cookie (siehe Punkt 6). Zum Schutz vor dem Erraten von Codes und vor Überlastung merkt sich der Server die IP-Adresse nur im Arbeitsspeicher: bei falschen Anmeldeversuchen höchstens 10 Minuten, zum Zählen der Anfragen pro Minute höchstens 2 Minuten. Besuche der Website werden nicht protokolliert.</li></ul>
<h3>4. Rechtsgrundlage</h3><p>Die Verarbeitung beruht auf deiner Einwilligung nach Art. 6 Abs. 1 lit. a DSGVO: Mit der Anforderung des Zugangscodes willigst du ein, dass Name und Klasse für die Blåbog gespeichert und angemeldeten Teilnehmenden angezeigt werden und dass Personen mit Erlaubnis des Komitees auf deiner Seite über dich schreiben, auch in den Teilen „Pinlig situation / Største bommert“ und „Citater“. Beim Absenden eines Beitrags willigst du in die Verarbeitung deines Textes und deiner Fotos ein. Für Fotos bestätigst du, dass alle erkennbaren Personen der Veröffentlichung in der Blåbog zugestimmt haben (Art. 6 Abs. 1 lit. a DSGVO, § 22 KUG). Der kurzfristige Schutz vor Missbrauch der Anmeldung und die Beantwortung von E-Mails beruhen auf unserem berechtigten Interesse an einem sicheren Betrieb und daran, Anfragen zu beantworten (Art. 6 Abs. 1 lit. f DSGVO). Alle Teilnehmenden sind mindestens 16 Jahre alt (Art. 8 DSGVO).</p>
<h3>5. Wer die Daten sieht</h3><p><b>Alle angemeldeten Teilnehmenden können alle Seiten mit Texten und Fotos lesen</b>, auch die Person, über die die Seite ist. Wer auf einer Seite geschrieben hat, sehen nur die Schreibenden dieser Seite und das Komitee. Frühere Fassungen eines Seitentextes sieht nur das Komitee. Nicht angemeldete Personen sehen nichts. Für den Druck geben wir Namen, Klassen, Texte und Fotos an eine Druckerei weiter, die sie nur für den Druck verwenden darf. Sobald die Druckerei feststeht, nennen wir sie hier. Die gedruckte Blåbog erhalten die Schülerinnen und Schüler des Jahrgangs.</p>
<h3>6. Cookies und externe Inhalte</h3><p>Wir setzen nur ein technisch notwendiges Cookie („blabog_session“), damit du angemeldet bleibst. Es wird nach 30 Tagen oder beim Abmelden ungültig. Dafür ist keine Einwilligung nötig (§ 25 Abs. 2 Nr. 2 TDDDG). Es gibt keine Analyse- oder Tracking-Werkzeuge, keine Werbung und keine eingebundenen Inhalte anderer Anbieter. Auch die Schriftarten liegen auf unserem Server. Wenn du ein Design oder die helle/dunkle Ansicht auswählst, wird deine Auswahl nur in deinem eigenen Browser gespeichert (Local Storage), damit sie beim nächsten Besuch gleich bleibt. Sie wird nicht an uns übertragen und ist für die von dir gewünschte Funktion erforderlich (§ 25 Abs. 2 Nr. 2 TDDDG).</p>
<h3>7. Speicherort und Sicherheit</h3><p>Die Website läuft auf einem gemieteten Server der Hetzner Online GmbH, Industriestr. 25, 91710 Gunzenhausen, in einem Rechenzentrum in Deutschland. Hetzner verarbeitet die Daten nur in unserem Auftrag; dafür besteht ein Auftragsverarbeitungsvertrag (Art. 28 DSGVO). Die Daten der Website werden nicht in Länder außerhalb der EU übermittelt. Die Verbindung ist per HTTPS verschlüsselt. Einmal pro Woche wird eine Sicherungskopie auf einen privaten Rechner des Verantwortlichen in Deutschland übertragen; es werden höchstens die letzten vier Kopien aufbewahrt, und sie werden verschlüsselt gespeichert. Zugang haben nur angemeldete Nutzerinnen und Nutzer mit persönlichem Code, Fotos sind nicht öffentlich abrufbar.</p>
<h3>8. Speicherdauer</h3><p>Wir löschen alle Daten spätestens 4 Wochen nach Auslieferung der gedruckten Blåbog vollständig: Zugangsdaten, Texte, Fotos, Reaktionen, Anfragen, Meldungen und E-Mails, einschließlich Sicherungskopien. Wird ein Text auf einer Seite geändert oder gelöscht, werden die letzten 20 früheren Fassungen aufbewahrt, damit das Komitee einen gelöschten oder zerstörten Text wiederherstellen kann. Nur das Komitee sieht sie; sie werden zusammen mit der Seite und allen anderen Daten gelöscht. Fotos entfernt das Komitee auf Anfrage; sie werden dann sofort vom Server gelöscht und verschwinden spätestens nach vier Wochen auch aus den Sicherungskopien.</p>
<h3>9. Deine Rechte</h3><p>Du hast das Recht auf Auskunft (Art. 15 DSGVO), Berichtigung (Art. 16), Löschung (Art. 17), Einschränkung der Verarbeitung (Art. 18), Datenübertragbarkeit (Art. 20) und Widerspruch (Art. 21). Du kannst deine Einwilligung jederzeit mit Wirkung für die Zukunft widerrufen (Art. 7 Abs. 3 DSGVO), am einfachsten, indem du deine Texte auf den Seiten, auf denen du schreibst, löschst oder uns schreibst. Nach dem Druckschluss erfasst ein Widerruf bereits gedruckte Exemplare nicht mehr; deine Daten auf dem Server löschen wir trotzdem. Steht auf deiner Seite ein Text, den du nicht möchtest, oder bist du auf einem Foto zu sehen und möchtest das nicht, melde dich, dann entfernen wir es. Du hast außerdem das Recht, dich bei einer Datenschutz-Aufsichtsbehörde zu beschweren (Art. 77 DSGVO), zuständig ist das Unabhängige Landeszentrum für Datenschutz Schleswig-Holstein (ULD), Holstenstraße 98, 24103 Kiel, mail@datenschutzzentrum.de.</p>
<h3>10. Freiwilligkeit</h3><p>Die Teilnahme ist freiwillig. Wer nichts schreibt, hat dadurch keine Nachteile.</p>
<p class="note">Stand: ${STAND}</p>`};
// the footer texts (rules, who sees what) as a page of their own; the standard design links to it instead of showing them everywhere
function rulesView(){app.innerHTML=`<article class="legal">${me?"":`<a class="back" href="#">← Til login</a>`}<h2>Regler og dine data</h2>${[...document.querySelectorAll("#info>div")].map(d=>{const b=d.querySelector("b").textContent;return `<h3>${esc(b)}</h3><p>${esc(d.textContent.slice(b.length))}</p>`}).join("")}</article>`;window.scrollTo(0,0)}
const LEGALS=["impressum","datenskydd","databeskyttelse","regler"];
function legalView(k){
  if(k==="regler"){rulesView();return}
  app.innerHTML=`<article class="legal">${me?"":`<a class="back" href="#">← Til login</a>`}${LEGAL[k]}${k==="impressum"?`<p class="note">Kort på dansk: Her står, hvem der driver siden, og hvordan du kontakter os. Siden er et selvstændigt elevprojekt og drives ikke af ${SITE.SCHOOL_NAME}.</p>`:k==="datenskydd"?`<p class="note">På dansk: <a href="#databeskyttelse">Læs hele databeskyttelseserklæringen på dansk</a>.</p>`:""}</article>`;
  window.scrollTo(0,0);
}
function showLogin(){
  redraw=null;if(LEGALS.includes(hsh())){view("out");document.getElementById("nav").hidden=true;tabs.innerHTML="";legalView(hsh());return}
  view("login");document.getElementById("nav").hidden=true;tabs.innerHTML="";document.getElementById("hello").textContent="";
  app.innerHTML=`<header class="front"><h2>Blåbog</h2><p>2027</p></header><form class="form login" id="lf"><h3>Log ind</h3><p class="sub">Skriv den kode, du har fået af blåbogsudvalget. Har du ikke fået en, så skriv til udvalget på Microsoft Teams. Dit navn kommer først på siden, når du selv har bedt om en kode. Læs, <a href="#databeskyttelse">hvordan vi passer på dine data</a>.</p><label for="lc">Din kode</label><input type="text" id="lc" placeholder="F.eks. K7QM-2XPD" autocomplete="one-time-code" autocapitalize="characters" spellcheck="false"><button class="btn full" type="submit">Log ind</button><div class="err" id="lerr" role="alert"></div></form>`;
  document.getElementById("lf").addEventListener("submit",async e=>{e.preventDefault();const err=document.getElementById("lerr");err.textContent="";try{await api("/api/login",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({code:document.getElementById("lc").value})});await start()}catch(x){if(x.message!=="login")err.textContent=x.message}});
  document.getElementById("lc").focus();
}
function setBadge(n){const b=document.getElementById("navIB");if(!b)return;document.getElementById("menuB").textContent=n?`Menu (${n>99?"99+":n})`:"Menu";b.hidden=!n;b.textContent=n>99?"99+":n;document.getElementById("navI").setAttribute("aria-label",n?`Indbakke, ${n} nye`:"Indbakke")}
let inboxAt=0;
async function refreshInbox(force){if(!me||(!force&&Date.now()-inboxAt<3000))return;inboxAt=Date.now();try{const r=await api("/api/inbox");me.inbox=r.counts;setBadge(r.counts.badge)}catch(e){}}
const ST={open:"Venter",approved:"Godkendt",rejected:"Afvist"};
async function inboxView(){
  app.innerHTML=`<div class="empty">Henter ...</div>`;
  let r;try{r=await api("/api/inbox")}catch(e){return}
  if(hsh()!=="indbakke")return;
  const c=r.counts,mine=r.requests;
  const adm=me.admin?`<div class="form"><h3>Til redaktionen</h3>${c.requests||c.reports?`<p class="sub" style="margin:0">${c.requests?`<b>${c.requests}</b> ${c.requests===1?"anmodning":"anmodninger"} om at skrive venter på svar.`:""}${c.requests&&c.reports?"<br>":""}${c.reports?`<b>${c.reports}</b> ${c.reports===1?"side er anmeldt":"sider er anmeldt"}.`:""}</p><a class="btn" href="#redaktion" style="margin-top:14px">Åbn Redaktion</a>`:`<p class="sub" style="margin:0">Der er ikke noget lige nu.</p>`}</div>`:"";
  const own=me.admin&&!mine.length?"":`<div class="form"><h3>Sider, du har spurgt om</h3>${mine.map(a=>`<div class="item"><div><a href="#elev-${esc(a.student_id)}" style="color:inherit;font-weight:600">${esc(a.student)}</a> <span style="color:var(--soft);font-size:14px">${esc(gl(a.cls))} · spurgt ${fmt(a.created)}</span>${a.new?` <span class="tag" style="background:var(--gold);color:#14213d;margin:0">Ny</span>`:""}<br><small style="color:var(--soft)">${a.status==="approved"?"Du kan nu skrive på siden.":a.status==="rejected"?"Udvalget har sagt nej. Du kan spørge igen på siden.":"Udvalget har ikke svaret endnu."}</small></div><span class="chip ${esc(a.status)}">${ST[a.status]||esc(a.status)}</span></div>`).join("")||`<p class="sub" style="margin:0">Du har ikke spurgt om lov endnu. Gå ind på en af de andres sider, og tryk på "Spørg om lov til at skrive".</p>`}</div>`;
  app.innerHTML=`<section><div class="bar"><div><h2>Indbakke</h2><p>${me.admin?"Her er svar fra udvalget og det, redaktionen skal kigge på.":"Her kan du se, hvad udvalget har svaret."}</p></div></div><div class="ibx">${adm}${own}</div></section>`;
  if(mine.some(a=>a.new)){try{await api("/api/inbox/seen",{method:"POST"})}catch(e){}}
  const n=c.requests+c.reports;me.inbox={...c,new:0,badge:n};setBadge(n);
  if(mine.some(a=>a.new&&a.status==="approved"))await load().then(()=>{me.inbox={...c,new:0,badge:n}}).catch(()=>{});
}
async function start(){
  try{me=await api("/api/me")}catch(e){return}
  await load();
  document.getElementById("nav").hidden=false;document.getElementById("navA").hidden=!me.admin;setBadge(me.inbox?me.inbox.badge:0);inboxAt=Date.now();const ns=document.getElementById("navS");ns.hidden=me.cls==="admin";ns.href="#elev-"+encodeURIComponent(me.id);
  document.getElementById("hello").textContent=(me.cls==="admin"?"Logget ind som redaktion.":`Logget ind som ${me.name}, ${me.cls===T?"lærer":me.cls}${me.admin?" (redaktion)":""}.`)+(me.lock.locked?" Alle sider er låst, fordi blåbogen skal trykkes.":me.lock.lock_at?` Siderne låses ${fmtT(me.lock.lock_at)}.`:"");
  route();
}
function renderTabs(active){tabs.innerHTML=`<a role="tab" href="#klasse-alle" aria-selected="${active==="alle"}">Alle<small>${students.length}</small></a>`+GROUPS.map(c=>`<a role="tab" href="#klasse-${c}" aria-selected="${c===active}">${gl(c)}<small>${students.filter(s=>s.cls===c).length}</small></a>`).join("")}
function listView(){
  redraw=listView;
  const all=cls==="alle",list=students.filter(s=>(all||s.cls===cls)&&s.name.toLowerCase().includes(q.toLowerCase())),bog=bogD();
  const note=s=>(!bog&&all?esc(gl(s.cls))+(bookNote(s)?" · ":""):"")+bookNote(s);
  const none=`<div class="empty">${students.some(s=>all||s.cls===cls)?`Vi fandt ingen med navnet "${esc(q)}".`:"Her er ingen endnu."}</div>`;
  const grid=l=>`<div class="grid">${l.map(s=>card(s,note(s))).join("")}</div>`;
  const title=bog&&all?"Hele årgangen":all?"Alle sider":cls===T?"Lærere":"Klasse "+esc(cls);
  const box=`<input class="search" id="q" type="search" ${bog?"":`placeholder="Søg efter navn" `}value="${esc(q)}" aria-label="Søg efter navn">`;
  app.innerHTML=`<div class="bar"><div><h2>${title}</h2>${bog?"":`<p>${list.length} ${all?"deltagere":cls===T?"lærere":"elever"}. Klik på et navn for at læse siden.</p>`}</div>${bog?`<div class="sw"><label for="q">Søg efter navn</label>${box}</div>`:box}</div>
  ${!list.length?none:bog&&all?GROUPS.map(g=>[g,list.filter(s=>s.cls===g)]).filter(x=>x[1].length).map(([g,l])=>`<section class="grp"><h3>${esc(gl(g))}</h3>${grid(l)}</section>`).join(""):grid(list)}`;
  const i=document.getElementById("q");i.addEventListener("input",()=>{q=i.value;const p=i.selectionStart;listView();const j=document.getElementById("q");j.focus();j.setSelectionRange(p,p)});
}
const picsHTML=ps=>ps.length?`<div class="pics">${ps.map((p,i)=>`<button type="button" data-src="/api/photos/${esc(p)}" aria-label="Vis billede ${i+1}"><img src="/api/photos/${esc(p)}" alt="Billede ${i+1}" loading="lazy"></button>`).join("")}</div>`:"";
const hasContent=p=>!!(p.text||p.blunder||p.ten_years||p.quotes.length||p.photos.length);
const quotesHTML=p=>`<ul class="quotes">${p.quotes.map(c=>`<li><p>»${esc(c.q)}«</p>${c.w?`<small>${esc(c.w)}</small>`:""}</li>`).join("")}</ul>`;
function pageHTML(p){const fn=esc(first(p.student.name));
  const sec=(t,x,c="")=>x?`<section class="msg part ${c}"><h3>${t}</h3><p class="pagetext">${esc(x)}</p></section>`:"";
  const lidt=p.text||p.photos.length?`<section class="msg part"><h3>Lidt om ${fn}</h3>${p.text?`<p class="pagetext">${esc(p.text)}</p>`:""}${picsHTML(p.photos)}</section>`:"";
  const two=p.blunder||p.ten_years?`<div class="duo">${sec("Pinlig situation / Største bommert",p.blunder,"soft")}${sec("Om ti år",p.ten_years,"blue")}</div>`:"";
  const quotes=p.quotes.length&&!bogD()?`<section class="msg part"><h3>Citater</h3>${quotesHTML(p)}</section>`:"";
  const body=hasContent(p)?`<article>${lidt}${two}${quotes}<div id="rx"></div>${p.updated?`<p class="meta">Sidst rettet ${fmt(p.updated)}${p.updated_by?" af "+esc(p.updated_by):""}</p>`:""}</article>`:`<div class="empty">Der er ikke skrevet noget om ${fn} endnu.</div>`;
  return body+(p.editors?`<p class="note">Kan skrive her: ${p.editors.length?p.editors.map(esc).join(", "):"ingen endnu"}${me.admin?" (kan ændres under Redaktion)":""}</p>`:"")}
function formHTML(p){const fn=esc(first(p.student.name));return `<form class="sheet" id="f" novalidate>
  <label for="fText" class="sheet-l">Lidt om ${fn}</label><p class="hint" id="fTextH">${p.student.cls===T?`Hvad vil I huske ${fn} for?`:`Hvem er ${fn}, når læreren ikke kigger?`} I skriver alle sammen i den samme tekst.</p>
  <div class="tw"><textarea id="fText" class="bigtext" maxlength="6000" aria-describedby="fTextH">${esc(p.text)}</textarea></div><p class="count" id="cnt"></p>
  <label for="fBl" class="sheet-l">Pinlig situation / Største bommert</label><p class="hint" id="fBlH">${fn} skal også kunne grine af den, så ikke noget sårende.</p>
  <textarea id="fBl" class="smalltext" maxlength="400" aria-describedby="fBlH">${esc(p.blunder)}</textarea><p class="count" id="cntBl"></p>
  <label for="fTi" class="sheet-l">Om ti år</label><p class="hint" id="fTiH">Hvor er ${fn} i 2037? En sætning eller to er nok.</p>
  <textarea id="fTi" class="smalltext" maxlength="200" aria-describedby="fTiH">${esc(p.ten_years)}</textarea><p class="count" id="cntTi"></p>
  <fieldset class="qset"><legend class="sheet-l">Citater</legend><p class="hint">Hvad siger ${fn} altid? Skriv gerne, hvor eller hvornår.</p><div id="qs"></div><button class="btn ghost" type="button" id="qAdd">+ Tilføj citat</button></fieldset>
  <div class="sheet-bar"><span class="meta" style="margin:0">${p.updated?`Sidst gemt ${fmt(p.updated)}${p.updated_by?" af "+esc(p.updated_by):""}`:"Her er helt tomt. Skriv bare løs."}</span></div><div id="rx"></div>
  <label>Billeder, hvis du har nogle gode (højst 12)</label>${me.admin?"":`<p class="note" style="margin:0 0 8px">Når et billede er gemt, kan kun udvalget slette det.</p>`}<div class="drop" id="drop" role="button" tabindex="0">Træk billeder herind, eller <u>vælg dem her</u><input type="file" id="file" accept="image/jpeg,image/png,image/webp" multiple></div><div class="thumbs" id="thumbs"></div>
  <label class="check"><input type="checkbox" id="fOk" ${p.photos.length?"checked":""}><span>Alle, der kan genkendes på billederne, har sagt ja til at være med i blåbogen, og jeg har selv taget billederne eller har fået lov af fotografen.</span></label>
  <label class="check"><input type="checkbox" id="fGdpr"><span>Jeg har læst <a href="#databeskyttelse" target="_blank">databeskyttelseserklæringen</a>, ved at alle, der er logget ind, kan læse siden (også ${fn}), og giver samtykke til, at teksten og billederne bruges til blåbogen.</span></label>
  <button class="btn" type="submit" id="fSend" style="margin-top:18px">Gem siden</button><div class="err" id="err" role="alert"></div>
  ${p.editors?`<p class="note">Kan skrive her: ${p.editors.length?p.editors.map(esc).join(", "):"ingen endnu"}</p>`:""}</form>`}
async function studentView(s){
  app.innerHTML=`<a class="back tb" href="#klasse-${esc(s.cls)}">← Tilbage til ${esc(gl(s.cls))}</a><div class="who">${av(s)}<div><h2><span class="nm">${esc(s.name)}</span><span class="sk">Skriv om ${esc(first(s.name))}</span></h2><p><span class="sk">${esc(s.name)}, </span>${esc(gl(s.cls))}</p></div></div><div id="pv"><div class="empty">Henter ...</div></div>`;
  let p;try{p=await api("/api/pages/"+encodeURIComponent(s.id))}catch(e){if(e.message!=="login")document.getElementById("pv").innerHTML=`<div class="empty">${esc(e.message)}</div>`;return}
  if(hsh()!=="elev-"+s.id)return;
  const pv=document.getElementById("pv"),fn=esc(first(s.name));
  if(p.can_edit){redraw=null;document.querySelector(".who").classList.add("skriv");pv.innerHTML=formHTML(p)+(me.admin?`<div class="form" id="hist" style="margin-top:18px"><h3>Tidligere udgaver</h3><p class="sub">Kun udvalget kan se dem. De sidste 20 udgaver af teksten gemmes, så en slettet eller ødelagt tekst kan hentes tilbage.</p><button class="btn ghost full" type="button" id="histB">Vis tidligere udgaver</button><div class="err" id="histE" role="alert"></div><div id="histL"></div></div>`:"");bindForm(p,()=>studentView(s));drawReacts(p);if(me.admin)document.getElementById("histB").addEventListener("click",()=>historyList(s));return}
  const lockedAll=!!(me.lock&&me.lock.locked)&&!p.locked_out,canAsk=!p.own&&!p.locked_out&&!lockedAll;
  // the neighbours in the same class, for "Forrige" and "Næste" in the standard design
  const same=students.filter(x=>x.cls===s.cls),at=same.findIndex(x=>x.id===s.id),step=(x,t)=>x?`<a href="#elev-${esc(x.id)}">${t}: ${esc(x.name)}</a>`:"<span></span>";
  const draw=()=>{
    const accP=`<p class="sub" style="margin:0" id="accP">${p.locked_out?`Siderne er låst, fordi blåbogen skal trykkes. Skal der rettes noget på ${fn}s side, så skriv til udvalget.`:p.own?"Det er de andre, der skriver her. Du kan læse med, men ikke rette noget.":lockedAll?"Blåbogen skal trykkes, så nu kan man kun læse siderne.":p.request==="open"?"Du har spurgt om lov. Nu mangler du bare svar fra udvalget.":p.request==="rejected"?"Udvalget sagde nej, sidst du spurgte. Du kan spørge igen eller skrive til dem på Teams.":`Vil du skrive noget om ${fn}? Så spørg udvalget om lov.`}</p>`,accB=`${canAsk?`<button class="btn full" type="button" id="accB" style="margin-top:14px" ${p.request==="open"?"disabled":""}>${p.request==="open"?"Du har spurgt":"Spørg om lov til at skrive"}</button>`:""}`,title=`${p.locked_out||lockedAll?"Låst":p.own?"Din side":"Skriv om "+fn}`,rep=`<button class="linkbtn" type="button" id="repB">Meld indholdet til udvalget</button>`;
    if(!bogD())pv.innerHTML=`<div class="page"><section>${pageHTML(p)}${rep}</section><div class="form"><h3>${title}</h3>${accP}${accB}</div></div>`;
    else{
      const quotes=p.quotes.length?`<section class="qbook s${shade(s)}"><div><h3>Citater</h3>${quotesHTML(p)}</div></section>`:"",acc=`<div class="acc">${canAsk?"":`<h3>${title}</h3>`}${accP}${accB}</div>`;
      pv.innerHTML=(hasContent(p)?`<div class="page read"><section>${pageHTML(p)}${rep}</section><aside>${quotes}${acc}</aside></div>`:`<div class="tomside">${card({...s,chars:0,photos:0},"stadig tom")}<div><p class="big">Der er ikke skrevet noget om ${fn} endnu.${canAsk&&p.request!=="open"?" Kender du en god historie?":""}</p>${acc}</div></div>`)+`<nav class="bladr" aria-label="Bladr i klassen">${step(same[at-1],"Forrige")}${step(same[at+1],"Næste")}</nav>`;
    }
    document.getElementById("repB")?.addEventListener("click",()=>openReport(s));
    document.getElementById("accB")?.addEventListener("click",()=>openAccess(s));
    drawReacts(p);
  };
  redraw=draw;draw();
}
const histText=v=>[["Lidt om",v.text],["Pinlig situation / Største bommert",v.blunder],["Om ti år",v.ten_years],["Citater",v.quotes.map(c=>`»${c.q}«${c.w?` (${c.w})`:""}`).join("\n")]].filter(x=>x[1]).map(x=>x[0]+":\n"+x[1]).join("\n\n");
async function historyList(s){
  const l=document.getElementById("histL");l.innerHTML=`<p class="note">Henter ...</p>`;
  let h;try{h=await api(`/api/admin/pages/${encodeURIComponent(s.id)}/history`)}catch(x){if(x.message!=="login")l.innerHTML=`<p class="err">${esc(x.message)}</p>`;return}
  l.innerHTML=h.length?h.map(v=>`<div style="border-top:1px solid var(--line);padding:10px 0"><small style="color:var(--soft)">Udgave ${+v.version}${v.updated?" · "+esc(fmtT(v.updated)):""}${v.updated_by?" · "+esc(v.updated_by):""}</small><p style="white-space:pre-wrap;margin:6px 0">${esc(histText(v))||`<i>(tom)</i>`}</p><button class="mini" type="button" data-hist="${+v.id}">Gendan denne udgave</button></div>`).join(""):`<p class="note">Der er ingen tidligere udgaver endnu.</p>`;
  l.querySelectorAll("[data-hist]").forEach(b=>b.addEventListener("click",()=>{const he=document.getElementById("histE");he.textContent="";if(dirty){he.textContent="Gem eller fortryd dine ændringer først.";return}confirmDo("Gendan denne udgave?","Den nuværende tekst bliver erstattet. Den gemmes også som tidligere udgave, så du kan skifte tilbage.",async()=>{try{await api(`/api/admin/pages/${encodeURIComponent(s.id)}/history/${b.dataset.hist}/restore`,{method:"POST"});await load();studentView(s)}catch(x){if(x.message!=="login")he.textContent=x.message}},"Gendan")}));
}
function mineView(){
  redraw=mineView;
  const list=students.filter(s=>me.can_edit.includes(s.id));
  app.innerHTML=`<section class="mine"><div class="bar"><div><h2>Skriv om andre</h2><p>${me.admin?"Du er med i redaktionen, så du kan skrive på alle sider.":"Her er de sider, du må skrive på. Vil du skrive om flere, så gå ind på deres side, og spørg om lov."}</p></div></div>
  <div class="grid">${list.map(s=>card(s,`${esc(gl(s.cls))} · ${s.chars?s.chars+" tegn":"tom"}${s.photos?" · "+s.photos+" billeder":""}`)).join("")||(me.admin?"":`<div class="empty">Her er ingen sider endnu. Når du får lov til at skrive om nogen, dukker de op her.</div>`)}</div></section>`;
}
function bindForm(p,onDone){
  dirty=false;
  const keep=[...p.photos];const add=[];
  const f=document.getElementById("f"),t=document.getElementById("fText"),cnt=document.getElementById("cnt"),th=document.getElementById("thumbs"),drop=document.getElementById("drop"),file=document.getElementById("file"),err=document.getElementById("err"),send=document.getElementById("fSend");
  const bl=document.getElementById("fBl"),ti=document.getElementById("fTi"),qs=document.getElementById("qs"),qAdd=document.getElementById("qAdd");
  [[t,cnt],[bl,document.getElementById("cntBl")],[ti,document.getElementById("cntTi")]].forEach(([el,out])=>{const upd=()=>{out.textContent=`${el.value.length} / ${el.maxLength} tegn`};upd();el.addEventListener("input",()=>{dirty=true;upd()})});
  // quotes: one row each, read back from the inputs when saving
  const qFull=()=>{qAdd.disabled=qs.children.length>=20};
  const addQ=(c,focus)=>{const r=document.createElement("div");r.className="qrow";r.innerHTML=`<input type="text" class="qq" maxlength="200" placeholder="Citat" aria-label="Citat" value="${esc(c.q)}"><input type="text" class="qw" maxlength="60" placeholder="Hvor eller hvornår?" aria-label="Hvor eller hvornår" value="${esc(c.w)}"><button type="button" aria-label="Fjern citat">×</button>`;
    r.addEventListener("input",()=>{dirty=true});r.querySelector("button").addEventListener("click",()=>{r.remove();dirty=true;qFull();qAdd.focus()});r.addEventListener("keydown",e=>{if(e.key==="Enter"&&e.target.matches("input"))e.preventDefault()});qs.append(r);qFull();if(focus)r.querySelector("input").focus()};
  p.quotes.forEach(c=>addQ(c));qAdd.addEventListener("click",()=>addQ({q:"",w:""},true));
  const drawT=()=>{th.innerHTML=keep.map((x,i)=>`<div><img src="/api/photos/${esc(x)}" alt="Billede ${i+1}">${me.admin?`<button type="button" data-k="${i}" aria-label="Fjern billede">×</button>`:""}</div>`).join("")+add.map((x,i)=>`<div><img src="${x.url}" alt="Nyt billede ${i+1}"><button type="button" data-a="${i}" aria-label="Fjern billede">×</button></div>`).join("");
    th.querySelectorAll("[data-k]").forEach(b=>b.addEventListener("click",()=>{keep.splice(+b.dataset.k,1);dirty=true;drawT()}));th.querySelectorAll("[data-a]").forEach(b=>b.addEventListener("click",()=>{URL.revokeObjectURL(add[+b.dataset.a].url);add.splice(+b.dataset.a,1);drawT()}))};drawT();
  const addFiles=fl=>{err.textContent="";for(const x of [...fl]){if(keep.length+add.length>=12){err.textContent="Højst 12 billeder pr. side.";break}if(!/^image\/(jpeg|png|webp)$/.test(x.type)){err.textContent="Kun JPG, PNG eller WebP.";continue}if(x.size>15e6){err.textContent="Et billede er større end 15 MB.";continue}add.push({file:x,url:URL.createObjectURL(x)});dirty=true}drawT()};
  drop.addEventListener("click",()=>file.click());drop.addEventListener("keydown",e=>{if(e.key==="Enter"||e.key===" "){e.preventDefault();file.click()}});
  file.addEventListener("change",()=>{addFiles(file.files);file.value=""});
  drop.addEventListener("dragover",e=>{e.preventDefault();drop.classList.add("on")});drop.addEventListener("dragleave",()=>drop.classList.remove("on"));
  drop.addEventListener("drop",e=>{e.preventDefault();drop.classList.remove("on");addFiles(e.dataTransfer.files)});
  f.addEventListener("submit",async e=>{e.preventDefault();err.textContent="";const text=t.value.trim();
    if((keep.length||add.length)&&!f.fOk.checked){err.textContent="Sæt kryds ved, at alle på billederne har sagt ja.";return}
    if(!f.fGdpr.checked){err.textContent="Sæt kryds ved, at du har læst, hvordan dine data bruges.";return}
    const fd=new FormData();fd.append("text",text);fd.append("blunder",bl.value);fd.append("ten_years",ti.value);fd.append("quotes",JSON.stringify([...qs.children].map(r=>({q:r.querySelector(".qq").value,w:r.querySelector(".qw").value}))));fd.append("version",p.version);fd.append("keep",JSON.stringify(keep));fd.append("consent_photos",f.fOk.checked?"1":"0");fd.append("consent_privacy","1");add.forEach(a=>fd.append("files",a.file));
    send.disabled=true;send.textContent=add.length?"Sender billeder ...":"Gemmer ...";
    try{await api("/api/pages/"+encodeURIComponent(p.student.id),{method:"PUT",body:fd});dirty=false;await load();await onDone()}catch(x){if(x.message!=="login"){err.textContent=x.message;send.disabled=false;send.textContent="Gem siden"}}});
}
// First login of the main admin (and every upgrade): a new random code key + a new admin code before anything else.
function keySetupView(){
  app.innerHTML=`<section class="form" style="max-width:660px;margin:0 auto"><h3>Første login: lav en ny nøgle</h3><p class="sub">Før Redaktion kan bruges, laver Blåbog en ny, tilfældig nøgle, som beskytter alle login-koder (256 bit fra serverens kryptografiske tilfældighedsgenerator). Du får samtidig en ny admin-kode på 16 tegn. Koden fra serverens log og fra admin-code.txt holder op med at virke. Deltagere, der allerede har en kode, kan logge ind som før.</p><button class="btn full" type="button" id="ksB">Lav ny nøgle og admin-kode</button><div class="err" id="ksE" role="alert"></div><div id="ksOut"></div></section>`;
  document.getElementById("ksB").addEventListener("click",async e=>{e.target.disabled=true;try{const r=await api("/api/admin/key/rotate",{method:"POST",headers:{"Content-Type":"application/json"},body:"{}"});
    document.getElementById("ksB").hidden=true;
    document.getElementById("ksOut").innerHTML=`<h3 class="sec">Din nye admin-kode</h3><p class="sub">Den vises kun denne ene gang. Gem den i din password manager nu.</p><textarea readonly class="codes" id="ksCode">${esc(r.code)}</textarea><button class="btn ghost full" type="button" id="ksCpy">Kopiér koden</button><p class="note">Nøgle version ${+r.key.ver}, fingeraftryk <code>${esc(r.key.fingerprint)}</code>.</p><label class="check"><input type="checkbox" id="ksOk"><span>Jeg har gemt den nye kode</span></label><button class="btn full" type="button" id="ksGo" disabled>Videre til Redaktion</button>`;
    document.getElementById("ksCpy").addEventListener("click",async()=>{try{await navigator.clipboard.writeText(r.code)}catch(x){document.getElementById("ksCode").select()}});
    document.getElementById("ksOk").addEventListener("change",x=>{document.getElementById("ksGo").disabled=!x.target.checked});
    document.getElementById("ksGo").addEventListener("click",()=>{me.key_setup=false;if(location.hash==="#redaktion")route();else location.hash="#redaktion"});
  }catch(x){e.target.disabled=false;if(x.message!=="login")document.getElementById("ksE").textContent=x.message}});
}
async function keyCard(showCodes){
  const el=document.getElementById("keyC");if(!el)return;
  let k;try{k=await api("/api/admin/key")}catch(x){return}
  if(!el.isConnected)return;  // Redaktion was drawn again meanwhile
  el.innerHTML=`<h3>Nøgle til login-koder</h3><p class="sub" style="margin:0">Version ${+k.ver}${k.created?", lavet "+esc(fmtT(k.created)):""}. Fingeraftryk <code>${esc(k.fingerprint)}</code>.</p>${k.old_ver!==null?`<p class="note">${+k.on_old} deltagere bruger stadig den gamle nøgle. De flyttes automatisk, næste gang de logger ind. Når alle er flyttet, kan du glemme den gamle nøgle.</p><button class="btn ghost full" type="button" id="keyF">Glem gammel nøgle</button>`:k.on_old?`<p class="note">${+k.on_old} deltagere har en kode med en nøgle, der er glemt. De skal have en ny kode.</p>`:""}<button class="btn ghost full" type="button" id="keyN">Ny nøgle</button><div class="err" id="keyE" role="alert"></div>`;
  const rotate=async force=>{try{const r=await api("/api/admin/key/rotate",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({force})});showCodes([r],"Ny admin-kode (efter ny nøgle)");keyCard(showCodes)}catch(x){if(x.message==="login")return;if(!force&&/gamle nøgle/.test(x.message))confirmDo("Ny nøgle alligevel?",x.message,()=>rotate(true),"Lav ny nøgle");else document.getElementById("keyE").textContent=x.message}};
  document.getElementById("keyN").addEventListener("click",()=>confirmDo("Ny nøgle?","Blåbog laver en ny tilfældig nøgle til login-koderne, og du får en ny admin-kode (vises én gang). Deltagernes koder virker stadig og flyttes til den nye nøgle, når de logger ind.",()=>rotate(false),"Lav ny nøgle"));
  const f=document.getElementById("keyF");if(f)f.addEventListener("click",()=>confirmDo("Glem gammel nøgle?",`${k.on_old} deltagere har stadig en kode med den gamle nøgle. Deres koder holder op med at virke, og de skal have en ny kode.`,async()=>{try{await api("/api/admin/key/forget-old",{method:"POST"});keyCard(showCodes)}catch(x){document.getElementById("keyE").textContent=x.message}},"Glem den"));
}
async function adminView(){
  if(me.key_setup){app.innerHTML=`<div class="empty">Hovedadministratoren skal først logge ind og lave en ny nøgle. Derefter virker Redaktion igen.</div>`;return}
  const [st,ov]=await Promise.all([api("/api/admin/students"),api("/api/admin/overview")]);
  const lk=ov.lock,toLocal=t=>{if(!t)return"";const d=new Date(t*1000);d.setMinutes(d.getMinutes()-d.getTimezoneOffset());return d.toISOString().slice(0,16)};
  const li=r=>`<li><a href="#elev-${esc(r.id)}" style="color:inherit">${esc(r.name)}</a> <span style="color:var(--soft)">${esc(gl(r.cls))}</span></li>`;
  const ovHTML=`<div class="ovw">
   <div class="form"><h3>Overblik</h3><p class="sub" style="margin:0">Der er skrevet på ${ov.with_text} af ${ov.total} sider.</p>
    <details ${ov.empty.length?"open":""}><summary><b>${ov.empty.length} tomme sider</b></summary><ul>${ov.empty.map(li).join("")||"<li>Ingen</li>"}</ul></details>
    <details><summary><b>${ov.no_writers.length} sider, som ingen må skrive på</b></summary><ul>${ov.no_writers.map(li).join("")||"<li>Ingen</li>"}</ul></details></div>
   <div class="form"><h3>Anmodninger ${ov.requests.length?`<span class="tag" style="background:var(--gold);color:#14213d">${ov.requests.length} åbne</span>`:""}</h3>${ov.requests.map(r=>`<div class="rep"><b><a href="#elev-${esc(r.requester_id)}" style="color:inherit">${esc(r.requester)}</a></b> <span style="color:var(--soft);font-size:14px">${esc(gl(r.requester_cls))}</span> vil skrive på <b><a href="#elev-${esc(r.student_id)}" style="color:inherit">${esc(r.student)}</a>s</b> side <span style="color:var(--soft);font-size:14px">(${esc(gl(r.cls))}), ${fmt(r.created)}</span>${r.note?`<p>${esc(r.note)}</p>`:""}<div style="margin-top:6px"><button class="mini" type="button" data-req="${+r.id}" data-act="approve" style="margin:0">Godkend</button><button class="mini red" type="button" data-req="${+r.id}" data-act="reject">Afvis</button></div></div>`).join("")||`<p class="sub" style="margin:0">Ingen åbne anmodninger.</p>`}</div>
   <div class="form"><h3>Anmeldt indhold ${ov.reports.length?`<span class="tag" style="background:var(--gold);color:#14213d">${ov.reports.length} åbne</span>`:""}</h3>${ov.reports.map(r=>`<div class="rep"><b><a href="#elev-${esc(r.student_id)}" style="color:inherit">${esc(r.student)}</a></b> <span style="color:var(--soft);font-size:14px">anmeldt af ${esc(r.reporter)}, ${fmt(r.created)}</span><p>${esc(r.reason)}</p><button class="mini" type="button" data-res="${+r.id}" style="margin:0">Klaret</button></div>`).join("")||`<p class="sub" style="margin:0">Der er ikke anmeldt noget.</p>`}</div>
   <form class="form" id="lockF"><h3>Lås siderne</h3><p class="sub">Når siderne er låst, kan kun redaktionen skrive. Alle andre kan stadig læse.</p>
    <label class="check"><input type="checkbox" id="lockNow" ${lk.manual?"checked":""}><span>Lås alle sider nu</span></label>
    <label for="lockAt">Eller lås automatisk fra</label><input type="datetime-local" id="lockAt" value="${toLocal(lk.lock_at)}" style="width:100%;padding:10px 12px;border:1px solid var(--line);border-radius:12px;background:var(--bg);min-height:46px">
    <p class="note">${lk.locked?"<b>Status: låst.</b>":lk.lock_at?"Status: åben, låses "+fmtT(lk.lock_at)+".":"Status: åben."}</p>
    <button class="btn full" type="submit">Gem</button><div class="err" id="lerr2" role="alert"></div></form>${me.cls==="admin"?`<div class="form" id="keyC"></div>`:""}</div>`;
  const kids=st.filter(s=>s.cls!=="admin");const nm=Object.fromEntries(kids.map(s=>[s.id,s]));
  app.innerHTML=`<section><div class="bar"><div><h2>Redaktion</h2><p>${kids.length} deltagere · ${kids.filter(s=>s.chars).length} sider med tekst · ${kids.reduce((a,s)=>a+s.photos,0)} billeder</p></div><div class="acts" style="margin:0"><a class="btn" href="/api/admin/export">Eksportér alt (ZIP)</a>${me.cls==="admin"?`<button class="btn ghost" type="button" id="ownCode">Ny admin-kode</button>`:""}</div></div>
  ${ovHTML}<div class="page" style="grid-template-columns:minmax(0,1fr)"><div><h3 class="sec">Deltagere, koder og rettigheder</h3><div class="scroll"><table class="tbl"><thead><tr><th>Navn</th><th>Klasse</th><th>Side</th><th>Må skrive på</th><th></th></tr></thead><tbody>${kids.map(s=>`<tr><td><a href="#elev-${esc(s.id)}" style="color:inherit">${esc(s.name)}</a>${s.admin?` <span class="tag" style="margin:0">admin</span>`:""}</td><td>${esc(gl(s.cls))}</td><td>${s.chars?+s.chars+" tegn":"tom"}${s.photos?", "+(+s.photos)+" bill.":""}<br><small style="color:var(--soft)">${+s.editors} må skrive</small></td><td>${s.can_edit.map(i=>nm[i]?esc(first(nm[i].name)):"").filter(Boolean).join(", ")||`<span style="color:var(--soft)">ingen</span>`}</td><td class="tact"><button class="mini" type="button" data-perm="${esc(s.id)}">Rettigheder</button><button class="mini" type="button" data-reset="${esc(s.id)}">Ny kode</button><button class="mini" type="button" data-adm="${esc(s.id)}" data-on="${s.admin?0:1}" data-n="${esc(s.name)}">${s.admin?"Fjern admin":"Gør til admin"}</button><button class="mini red" type="button" data-rm="${esc(s.id)}" data-n="${esc(s.name)}">Slet</button></td></tr>`).join("")||`<tr><td colspan="5">Ingen deltagere endnu. Tilføj dem til højre.</td></tr>`}</tbody></table></div><p class="note">"Rettigheder" bestemmer, på hvis sider en person må skrive. Ingen kan skrive på sin egen side.</p></div>
  <div class="admgrid"><form class="form" id="addF"><h3>Tilføj deltagere</h3><p class="sub">Én pr. linje: <b>Navn;klasse</b>. Klasse er 24a, 24s, 24x, 24dem eller lærer. Koderne vises kun én gang, så kopiér dem. Giv dem bagefter rettigheder med knappen "Rettigheder".</p><label for="lines">Deltagere</label><textarea id="lines" placeholder="Anna Jensen;24a&#10;Noah Jørgensen;24s&#10;Karen Holm;lærer"></textarea><button class="btn full" type="submit">Opret og lav koder</button><div class="err" id="aerr" role="alert"></div><div id="codes"></div></form>
  <div class="form danger-zone"><h3>Slet alle data</h3><p class="sub">Når blåbogen er trykt: sletter alle deltagere, sider, billeder og rettigheder. Kun hovedadministratorens login bliver tilbage; udvalgets admin-konti slettes også.</p><label for="wipe">Skriv SLET ALT</label><input type="text" id="wipe" autocomplete="off"><button class="btn danger full" type="button" id="wipeB">Slet alt for altid</button><div class="err" id="werr" role="alert"></div></div></div></div></section>`;
  const showCodes=(list,title)=>{const txt=list.map(c=>`${c.name};${c.cls};${c.code}`).join("\n");document.getElementById("codes").innerHTML=`<h3 class="sec">${esc(title)}</h3><textarea readonly class="codes">${esc(txt)}</textarea><button class="btn full" type="button" id="prn">Udskriv kodekort</button><button class="btn ghost full" type="button" id="cpy">Kopiér koder</button><p class="note" id="cpm"></p>`;document.getElementById("prn").addEventListener("click",()=>printCodes(list));document.getElementById("cpy").addEventListener("click",async()=>{try{await navigator.clipboard.writeText(txt);document.getElementById("cpm").textContent="Kopieret."}catch(e){document.getElementById("cpm").textContent="Markér teksten og kopiér selv."}})};
  keyCard(showCodes);
  const oc=document.getElementById("ownCode");if(oc)oc.addEventListener("click",()=>confirmDo("Ny admin-kode?","Din nuværende kode holder op med at virke, og du bliver logget ud på andre enheder. Den nye kode vises kun én gang, så gem den med det samme.",async()=>{try{const r=await api("/api/admin/own-code",{method:"POST"});showCodes([r],"Ny admin-kode")}catch(x){alertErr(x)}},"Lav ny kode"));
  document.getElementById("addF").addEventListener("submit",async e=>{e.preventDefault();const err=document.getElementById("aerr");err.textContent="";try{const r=await api("/api/admin/students",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({lines:document.getElementById("lines").value})});await load();await adminView();if(r.created.length)showCodes(r.created,`${r.created.length} nye koder`);if(r.errors.length)document.getElementById("aerr").textContent="Ikke oprettet (tjek navn;klasse): "+r.errors.join(", ")}catch(x){err.textContent=x.message}});
  app.querySelectorAll("[data-req]").forEach(b=>b.addEventListener("click",async()=>{b.disabled=true;try{await api(`/api/admin/requests/${b.dataset.req}/${b.dataset.act}`,{method:"POST"})}catch(x){alertErr(x)}adminView();refreshInbox(true)}));
  app.querySelectorAll("[data-res]").forEach(b=>b.addEventListener("click",async()=>{await api(`/api/admin/reports/${b.dataset.res}/resolve`,{method:"POST"});adminView();refreshInbox(true)}));
  document.getElementById("lockF").addEventListener("submit",async e=>{e.preventDefault();const v=document.getElementById("lockAt").value;try{await api("/api/admin/lock",{method:"PUT",headers:{"Content-Type":"application/json"},body:JSON.stringify({locked:document.getElementById("lockNow").checked,lock_at:v?Math.floor(new Date(v).getTime()/1000):0})});await load();start()}catch(x){document.getElementById("lerr2").textContent=x.message}});
  app.querySelectorAll("[data-perm]").forEach(b=>b.addEventListener("click",()=>openPerm(nm[b.dataset.perm],kids)));
  app.querySelectorAll("[data-adm]").forEach(b=>b.addEventListener("click",()=>{const on=b.dataset.on==="1";confirmDo(on?`Gør ${b.dataset.n} til admin?`:`Fjern admin fra ${b.dataset.n}?`,on?"Personen kan så se Redaktion, oprette og slette deltagere, give rettigheder og skrive på alle sider undtagen sin egen. Brug det kun til blåbogsudvalget.":"Personen bliver en almindelig deltager igen og mister adgangen til Redaktion.",async()=>{try{await api(`/api/admin/students/${encodeURIComponent(b.dataset.adm)}/admin`,{method:"PUT",headers:{"Content-Type":"application/json"},body:JSON.stringify({admin:on})});await load();adminView()}catch(x){alertErr(x)}},on?"Gør til admin":"Fjern admin")}));
  app.querySelectorAll("[data-reset]").forEach(b=>b.addEventListener("click",()=>confirmDo("Ny kode?","Den gamle kode holder op med at virke med det samme.",async()=>{const r=await api(`/api/admin/students/${encodeURIComponent(b.dataset.reset)}/reset`,{method:"POST"});await adminView();showCodes([r],"Ny kode")},"Lav ny kode")));
  app.querySelectorAll("[data-rm]").forEach(b=>b.addEventListener("click",()=>confirmDo(`Slet ${b.dataset.n}?`,"Personen, personens side med billeder og alle rettigheder bliver slettet. Tekst, personen har skrevet på andres sider, bliver stående.",async()=>{await api("/api/admin/students/"+encodeURIComponent(b.dataset.rm),{method:"DELETE"});await load();adminView()})));
  document.getElementById("wipeB").addEventListener("click",async()=>{const err=document.getElementById("werr");try{await api("/api/admin/wipe",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({confirm:document.getElementById("wipe").value})});await load();adminView()}catch(x){err.textContent=x.message}});
}
const perm=document.getElementById("perm");let permFor=null,permSel=new Set(),permAll=[];
function drawPerm(){const q=document.getElementById("permQ").value.toLowerCase();
  const box=document.getElementById("permL"),groups={};
  box.innerHTML=GROUPS.map(g=>{const l=permAll.filter(s=>s.cls===g&&s.id!==permFor.id&&s.name.toLowerCase().includes(q));groups[g]=l;return l.length?`<div class="pgh"><h4>${esc(gl(g))}</h4><label class="pall"><input type="checkbox" data-all="${esc(g)}">Vælg alle i ${esc(gl(g))}</label></div>`+l.map(s=>`<label><input type="checkbox" value="${esc(s.id)}" ${permSel.has(s.id)?"checked":""}>${esc(s.name)}</label>`).join(""):""}).join("")||`<p class="note">Ingen matcher.</p>`;
  const sync=()=>box.querySelectorAll("[data-all]").forEach(a=>{const ids=groups[a.dataset.all].map(s=>s.id),n=ids.filter(x=>permSel.has(x)).length;a.checked=n===ids.length;a.indeterminate=n>0&&n<ids.length});
  box.querySelectorAll("input[value]").forEach(i=>i.addEventListener("change",()=>{i.checked?permSel.add(i.value):permSel.delete(i.value);permCount();sync()}));
  box.querySelectorAll("[data-all]").forEach(a=>a.addEventListener("change",()=>{groups[a.dataset.all].forEach(s=>{a.checked?permSel.add(s.id):permSel.delete(s.id)});box.querySelectorAll("input[value]").forEach(i=>{i.checked=permSel.has(i.value)});permCount();sync()}));
  sync()}
const permCount=()=>{document.getElementById("permP").textContent=`Vælg de sider, ${permFor.name} må skrive på. Valgt: ${permSel.size}.`};
function openPerm(s,all){permFor=s;permAll=[...all].sort((a,b)=>a.name.localeCompare(b.name,"da"));permSel=new Set(s.can_edit);document.getElementById("permT").textContent="Rettigheder for "+s.name;document.getElementById("permQ").value="";document.getElementById("permE").textContent="";permCount();drawPerm();perm.showModal()}
document.getElementById("permQ").addEventListener("input",drawPerm);
document.getElementById("permNo").addEventListener("click",()=>perm.close());
document.getElementById("permSave").addEventListener("click",async()=>{try{await api(`/api/admin/students/${encodeURIComponent(permFor.id)}/permissions`,{method:"PUT",headers:{"Content-Type":"application/json"},body:JSON.stringify({can_edit:[...permSel]})});perm.close();await load();adminView()}catch(x){document.getElementById("permE").textContent=x.message}});
const RX=["❤️","😂","🥹","👏","🔥","🎓","🙌"];
function drawReacts(p,open=false){
  const el=document.getElementById("rx");if(!el)return;
  if(!hasContent(p)){el.innerHTML="";return}
  const tip=r=>r.names.length<=3?r.names.join(", "):`${r.names.slice(0,2).join(", ")} og ${r.names.length-2} andre`;
  el.innerHTML=`<div class="reacts" role="group" aria-label="Reaktioner">${p.reactions.map(r=>`<button class="rp${r.mine?" on":""}" type="button" data-rx="${esc(r.emoji)}" data-tip="${esc(r.emoji+" "+tip(r))}" aria-pressed="${r.mine}" aria-label="${esc(r.emoji)} ${r.count}">${esc(r.emoji)} <b>${+r.count}</b></button>`).join("")}<button class="rp add" type="button" id="rxAdd" aria-label="Tilføj reaktion" aria-expanded="${open}">＋</button>${open?`<div class="picker">${RX.map(e=>`<button type="button" data-rx="${e}" class="${p.reactions.some(r=>r.emoji===e&&r.mine)?"on":""}" aria-label="Reagér med ${e}">${e}</button>`).join("")}</div>`:""}</div>`;
  el.querySelectorAll("[data-rx]").forEach(b=>b.addEventListener("click",async e=>{e.preventDefault();try{const r=await api(`/api/pages/${encodeURIComponent(p.student.id)}/react`,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({emoji:b.dataset.rx})});p.reactions=r.reactions;drawReacts(p)}catch(x){}}));
  document.getElementById("rxAdd").addEventListener("click",e=>{e.preventDefault();drawReacts(p,!open)});
}
function printCodes(list){
  const by={};list.forEach(c=>(by[c.cls]=by[c.cls]||[]).push(c));
  document.getElementById("printArea").innerHTML=Object.keys(by).sort().map(k=>`<h2>Blåbog 2027 · ${esc(gl(k))}</h2><div class="pcards">${by[k].sort((a,b)=>a.name.localeCompare(b.name,"da")).map(c=>`<div class="pcard"><b>${esc(c.name)}</b><small>Din personlige kode til blåbogen</small><div class="pc">${esc(c.code)}</div><small>Log ind på ${esc(location.origin)}</small><small>Giv ikke koden videre. Mister du den, så skriv til udvalget på Teams.</small></div>`).join("")}</div>`).join("");
  window.print();
}
const accD=document.getElementById("accD");let accFor=null;
function openAccess(s){accFor=s;document.getElementById("accDP").textContent=`Udvalget får besked. Siger de ja, finder du ${first(s.name)}s side under "Skriv om andre".`;document.getElementById("accT").value="";document.getElementById("accE").textContent="";accD.showModal()}
document.getElementById("accNo").addEventListener("click",()=>accD.close());
document.getElementById("accSend").addEventListener("click",async()=>{const e=document.getElementById("accE");try{await api(`/api/pages/${encodeURIComponent(accFor.id)}/request-access`,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({note:document.getElementById("accT").value})});accD.close();const b=document.getElementById("accB");if(b){b.textContent="Du har spurgt";b.disabled=true}const t=document.getElementById("accP");if(t)t.textContent="Du har spurgt om lov. Nu mangler du bare svar fra udvalget."}catch(x){if(x.message!=="login")e.textContent=x.message}});
const repD=document.getElementById("repD");let repFor=null;
function openReport(s){repFor=s;document.getElementById("repT").value="";document.getElementById("repE").textContent="";repD.showModal()}
document.getElementById("repNo").addEventListener("click",()=>repD.close());
document.getElementById("repSend").addEventListener("click",async()=>{const e=document.getElementById("repE");try{await api(`/api/pages/${encodeURIComponent(repFor.id)}/report`,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({reason:document.getElementById("repT").value})});repD.close();const b=document.getElementById("repB");if(b){b.textContent="Tak, udvalget har fået besked.";b.disabled=true}}catch(x){if(x.message!=="login")e.textContent=x.message}});
const alertErr=x=>{const e=document.getElementById("aerr");if(e&&x.message!=="login")e.textContent=x.message};
const ask=document.getElementById("ask");let askFn=null;
function confirmDo(t,p,fn,yes="Slet"){document.getElementById("askT").textContent=t;document.getElementById("askP").textContent=p;document.getElementById("askYes").textContent=yes;askFn=fn;ask.showModal()}
document.getElementById("askNo").addEventListener("click",()=>ask.close());
document.getElementById("askYes").addEventListener("click",async()=>{ask.close();try{await askFn()}catch(e){}});
const lb=document.getElementById("lb");
app.addEventListener("click",e=>{const b=e.target.closest(".pics button");if(b){document.getElementById("lbImg").src=b.dataset.src;lb.showModal()}});
document.getElementById("lbClose").addEventListener("click",()=>lb.close());lb.addEventListener("click",e=>{if(e.target===lb)lb.close()});
document.getElementById("logout").addEventListener("click",async e=>{e.preventDefault();await fetch("/api/logout",{method:"POST"});me=null;history.replaceState(null,"","/");showLogin()});
let dirty=false,lastHash=location.hash;
window.addEventListener("beforeunload",e=>{if(dirty){e.preventDefault();e.returnValue=""}});
function route(){
  if(dirty&&location.hash!==lastHash){if(!confirm("Du har ikke gemt endnu. Vil du gå alligevel?")){history.replaceState(null,"",lastHash||"#");return}dirty=false}
  lastHash=location.hash;
  const lh=hsh();
  redraw=null;view(me?"in":"out");
  if(LEGALS.includes(lh)){if(me)renderTabs(null);legalView(lh);return}
  if(!me){showLogin();return}
  if(me.key_setup&&me.cls==="admin"){renderTabs(null);keySetupView();return}
  const h=hsh();["navK","navM","navA","navS","navI"].forEach(i=>document.getElementById(i).removeAttribute("aria-current"));
  refreshInbox();
  if(h==="indbakke"){renderTabs(null);document.getElementById("navI").setAttribute("aria-current","page");inboxView();return}
  if(h==="mine"){renderTabs(null);document.getElementById("navM").setAttribute("aria-current","page");mineView();return}
  if(h==="redaktion"&&me.admin){renderTabs(null);document.getElementById("navA").setAttribute("aria-current","page");adminView().catch(()=>{});return}
  if(h.startsWith("elev-")){const s=byId(h.slice(5));if(s){cls=s.cls;renderTabs(cls);if(s.id===me.id)document.getElementById("navS").setAttribute("aria-current","page");studentView(s);window.scrollTo(0,0);return}}
  if(h.startsWith("klasse-")&&(GROUPS.includes(h.slice(7))||h.slice(7)==="alle")){if(cls!==h.slice(7))q="";cls=h.slice(7)}
  document.getElementById("navK").setAttribute("aria-current","page");renderTabs(cls);listView();
}
window.addEventListener("hashchange",route);
setInterval(()=>{if(document.visibilityState==="visible")refreshInbox()},60000);
fetch("/api/me").then(r=>r.ok?start():showLogin()).catch(showLogin);
}
