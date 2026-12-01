
Probleme mit den Csv Tabellen: 
- Ids stehen immer da wie "P002", "C001" und sind inconsistent zwischen Tabellen, für den Import und in der Datenbank, soll nur auf den Integer beschränkt werden

- Manche Daten wie comment_text in den labelled samples gehört zwar in die Ausgabe, soll aber nicht doppelt gespeichert werden

-Zahlen werden teilweise in Unterschiedlichen Formaten angegeben z.B 25.000 und 25000

- Plattformen sind nicht einheitlich z.B "Instagram" und "Insta", diese nicht seperat speichern 

- C02 als Beispiel hat deutsches Datum, ansonsten standard yyyy-mm-dd, verschiedene Datumsformate

-&lt;3 teilweise codierung falsch? Text Formatierungen und zeilenumbrüche müssten repariert werden.

-Edited Comments sind mehrfach da, aktuellster Kommentar hat das aktuellste edited_at 


- Manche Einträge mehrfach vorhanden z.B  Post PO11

-Kommentare ohne Post der existiert wird verworfen

-Leere KOmmentare werden verworfen