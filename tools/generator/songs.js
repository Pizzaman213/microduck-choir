/* The Microduck Christmas songbook. Every tune and text here is in the public domain.
   Melodies transcribed for this page; harmony is generated from the chord line by studio.js.
   melody: pitch:beats, written in a convenient key (the studio fits it to the ducks).
   chords: symbol:beats, same total as the melody.
   verses: one syllable per melody note. "Si-" joins to the next syllable, "one=" joins with a printed hyphen, "~" holds the last
   syllable over the next note, "/" breaks the printed line, "word|ee" forces a vowel. */
(function (G) {
'use strict';
G.SONGS = [
{
  id: 'jingle-bells', title: 'Jingle Bells', credit: 'James Lord Pierpont, 1857', bpm: 116, meter: '4/4',
  melody: `G3:1 E4:1 D4:1 C4:1 G3:3 G3:.5 G3:.5 G3:1 E4:1 D4:1 C4:1 A3:4 A3:1 F4:1 E4:1 D4:1 B3:4 G4:1 G4:1 F4:1 D4:1 E4:4
    G3:1 E4:1 D4:1 C4:1 G3:4 G3:1 E4:1 D4:1 C4:1 A3:3 A3:1 A3:1 F4:1 E4:1 D4:1 G4:1 G4:1 G4:1 G4:1 A4:1 G4:1 F4:1 D4:1 C4:2 G4:2
    E4:1 E4:1 E4:2 E4:1 E4:1 E4:2 E4:1 G4:1 C4:1.5 D4:.5 E4:4
    F4:1 F4:1 F4:1.5 F4:.5 F4:1 E4:1 E4:1 E4:.5 E4:.5 E4:1 D4:1 D4:1 E4:1 D4:2 G4:2
    E4:1 E4:1 E4:2 E4:1 E4:1 E4:2 E4:1 G4:1 C4:1.5 D4:.5 E4:4
    F4:1 F4:1 F4:1.5 F4:.5 F4:1 E4:1 E4:1 E4:.5 E4:.5 G4:1 G4:1 F4:1 D4:1 C4:4`,
  chords: 'C:4 C:4 C:4 F:4 Dm:4 G7:4 G7:4 C:4 C:4 C:4 C:4 F:4 Dm:4 C:4 G7:4 C:4 C:4 C:4 C:4 C:4 F:4 C:4 D7:4 G7:4 C:4 C:4 C:4 C:4 F:4 C:4 G7:4 C:4',
  verses: [`Dash- ing through the snow, in a / one- horse o- pen sleigh, / o'er the fields we go, / laugh- ing all the way. /
    Bells on bob- tail ring, / mak- ing spir- its bright; what / fun it is to ride and sing a / sleigh- ing song to- night! Oh, /
    Jin- gle bells, jin- gle bells, jin- gle all the way! /
    Oh what fun it is to ride in a one= horse o- pen sleigh, hey! /
    Jin- gle bells, jin- gle bells, jin- gle all the way! /
    Oh what fun it is to ride in a one= horse o- pen sleigh!`],
},
{
  id: 'deck-the-halls', title: 'Deck the Halls', credit: 'Welsh tune; words Thomas Oliphant, 1862', bpm: 120, meter: '4/4',
  melody: `G4:1.5 F4:.5 E4:1 D4:1 C4:1 D4:1 E4:1 C4:1 D4:.5 E4:.5 F4:.5 D4:.5 E4:1.5 D4:.5 C4:1 B3:1 C4:2
    G4:1.5 F4:.5 E4:1 D4:1 C4:1 D4:1 E4:1 C4:1 D4:.5 E4:.5 F4:.5 D4:.5 E4:1.5 D4:.5 C4:1 B3:1 C4:2
    D4:1.5 E4:.5 F4:1 D4:1 E4:1.5 F4:.5 G4:1 D4:1 E4:.5 F#4:.5 G4:1 A4:.5 B4:.5 C5:1 B4:1 A4:1 G4:2
    G4:1.5 F4:.5 E4:1 D4:1 C4:1 D4:1 E4:1 C4:1 A4:.5 A4:.5 A4:.5 A4:.5 G4:1.5 F4:.5 E4:1 D4:1 C4:2`,
  chords: `C:4 C:4 G7:4 C:1 G7:1 C:2 C:4 C:4 G7:4 C:1 G7:1 C:2
    G7:4 C:2 G:2 C:1 D7:1 G:2 G:1 D7:1 G:2 C:4 C:4 F:2 C:2 G7:2 C:2`,
  verses: [`Deck the halls with boughs of hol- ly, / Fa la la la la, la la la la. /
    'Tis the sea- son to be jol- ly, / Fa la la la la, la la la la. /
    Don we now our gay ap- par- el, / Fa la la, la la la, la la la. /
    Troll the an- cient Yule- tide car- ol, / Fa la la la la, la la la la.`,
    `See the blaz- ing Yule be- fore us, / Fa la la la la, la la la la. /
    Strike the harp and join the cho- rus, / Fa la la la la, la la la la. /
    Fol- low me in mer- ry mea- sure, / Fa la la, la la la, la la la. /
    While I tell of Yule- tide trea- sure, / Fa la la la la, la la la la.`,
    `Fast a- way the old year pass- es, / Fa la la la la, la la la la. /
    Hail the new, ye lads and lass- es, / Fa la la la la, la la la la. /
    Sing we joy- ous, all to- geth- er, / Fa la la, la la la, la la la. /
    Heed- less of the wind and weath- er, / Fa la la la la, la la la la.`],
},
{
  id: 'we-wish-you', title: 'We Wish You a Merry Christmas', credit: 'English traditional', bpm: 138, meter: '3/4', pickup: 1,
  melody: `D4:1 G4:1 G4:.5 A4:.5 G4:.5 F#4:.5 E4:1 E4:1 E4:1 A4:1 A4:.5 B4:.5 A4:.5 G4:.5 F#4:1 D4:1 D4:1
    B4:1 B4:.5 C5:.5 B4:.5 A4:.5 G4:1 E4:1 D4:.5 D4:.5 E4:1 A4:1 F#4:1 G4:2
    D4:1 G4:1 G4:1 G4:1 F#4:2 F#4:1 G4:1 F#4:1 E4:1 D4:2 A4:1 B4:1 A4:1 G4:1 D5:1 D4:1 D4:.5 D4:.5 E4:1 A4:1 F#4:1 G4:3`,
  chords: 'G:1 G:3 C:3 A7:3 D:3 B7:3 Em:2 D:1 C:1 D:2 G:3 G:3 D:3 Em:3 D:3 G:3 G:3 C:1 D:2 G:3',
  verses: [`We wish you a mer- ry Christ- mas, / we wish you a mer- ry Christ- mas, /
    we wish you a mer- ry Christ- mas and a hap- py New Year. /
    Good ti- dings we bring to you and your kin; / good ti- dings for Christ- mas and a hap- py New Year!`,
    `Oh, bring us a fig- gy pud- ding, / oh, bring us a fig- gy pud- ding, /
    oh, bring us a fig- gy pud- ding and a cup of good cheer. /
    Good ti- dings we bring to you and your kin; / good ti- dings for Christ- mas and a hap- py New Year!`,
    `We won't go un- til we get some, / we won't go un- til we get some, /
    we won't go un- til we get some, so ~ bring some out here! /
    Good ti- dings we bring to you and your kin; / good ti- dings for Christ- mas and a hap- py New Year!`],
},
{
  id: 'joy-to-the-world', title: 'Joy to the World', credit: 'Isaac Watts, 1719; tune arr. Lowell Mason, 1839', bpm: 96, meter: '4/4',
  melody: `D5:1 C#5:.75 B4:.25 A4:1.5 G4:.5 F#4:1 E4:1 D4:1.5 A4:.5 B4:1.5 B4:.5 C#5:1.5 C#5:.5 D5:1.5
    D5:.5 D5:.5 C#5:.5 B4:.5 A4:.5 A4:.75 G4:.25 F#4:.5 D5:.5 D5:.5 C#5:.5 B4:.5 A4:.5 A4:.75 G4:.25 F#4:.5
    F#4:.5 F#4:.5 F#4:.5 F#4:.5 F#4:.25 G4:.25 A4:1.5
    F#4:.5 D5:.75 B4:.25 A4:.75 G4:.25 F#4:.75 G4:.25 F#4:.5 E4:.5 D4:2`,
  chords: `D:4 D:1 A7:1 D:1.5 A:.5 G:2 A7:2 D:1.5 D:2 A7:1.5 D:.5 D:2 A7:1.5 D:.5 D:4 D:.5 G:1 D:1 D:1 A7:1 D:2`,
  verses: [`Joy to the world! the Lord is come; / Let earth re- ceive her King; /
    Let ev- 'ry heart pre- pare Him room, / and heav- en and na- ture ~ sing, /
    and heav- en and na- ture sing, / and heav- en, and heav- en, and na- ture sing.`,
    `Joy to the earth! the Sav- iour reigns; / let men their songs em- ploy, /
    while fields and floods, rocks, hills, and plains / re- peat the sound- ing joy, ~ ~ /
    re- peat the sound- ing ~ joy, / re- peat, re- peat the sound- ing joy. ~ ~`,
    `He rules the world with truth and grace, / and makes the na- tions prove /
    the glo- ries of His right- eous- ness, / and won- ders of His love, ~ ~ /
    and won- ders of His ~ love, / and won- ders, won- ders of His love. ~ ~`],
},
{
  id: 'silent-night', title: 'Silent Night', credit: 'Franz Xaver Gruber, 1818; English John Freeman Young, 1859', bpm: 138, beat: 'eighth', meter: '6/8',
  melody: `G4:1.5 A4:.5 G4:1 E4:3 G4:1.5 A4:.5 G4:1 E4:3 D5:2 D5:1 B4:3 C5:2 C5:1 G4:3
    A4:2 A4:1 C5:1.5 B4:.5 A4:1 G4:1.5 A4:.5 G4:1 E4:3 A4:2 A4:1 C5:1.5 B4:.5 A4:1 G4:1.5 A4:.5 G4:1 E4:3
    D5:2 D5:1 F5:1.5 D5:.5 B4:1 C5:3 E5:3 C5:1.5 G4:.5 E4:1 G4:1.5 F4:.5 D4:1 C4:6`,
  chords: 'C:6 C:6 G7:6 C:6 F:6 C:6 F:6 C:6 G7:6 C:6 C:3 G7:3 C:6',
  verses: [
    `Si-|ah lent|eh night,|ah ~ Ho-|oh ly|ee night,|ah ~ / All|oh is|ee calm,|ah all|oh is|ee bright,|ah /
     Round|ah yon|oh Vir-|eh gin,|ee Mo-|ah ther|eh and|ah Child,|ah ~ / Ho-|oh ly|ee In-|ee fant,|ah so|oh ten-|eh der|eh and|ah mild,|ah /
     Sleep|ee in|ee hea-|eh ven-|eh ly|ee peace,|ee / Sleep|ee in|ee hea-|eh ven-|eh ly|ee ~ ~ peace.|ee`,
    `Si-|ah lent|eh night,|ah ~ Ho-|oh ly|ee night,|ah ~ / Shep-|eh herds|eh quake|eh at|ah the|eh sight;|ah /
     Glo-|oh ries|ee stream|ee from|oh hea-|eh ven|eh a-|ah far,|ah ~ / Hea-|eh v'nly|ee hosts|oh sing|ee Al-|ah le-|eh lu-|oo ia!|ah ~ /
     Christ|ee the|eh Sa-|ah viour|eh is|ee born!|oh / Christ|ee the|eh Sa-|ah viour|eh is|ee ~ ~ born!|oh`,
    `Si-|ah lent|eh night,|ah ~ Ho-|oh ly|ee night,|ah ~ / Son|ah of|oh God,|ah love's|ah pure|oo light;|ah /
     Ra-|eh diant|ee beams|ee from|oh Thy|ah ho-|oh ly|ee face|eh ~ / With|ee the|eh dawn|oh of|oh re-|ee deem-|ee ing|ee grace;|eh ~ /
     Je-|ee sus,|oo Lord,|oh at|ah Thy|ah birth;|eh / Je-|ee sus,|oo Lord,|oh at|ah Thy|ah ~ ~ birth.|eh`,
  ],
},
{
  id: 'good-king-wenceslas', title: 'Good King Wenceslas', credit: 'Piae Cantiones tune, 1582; words John Mason Neale, 1853', bpm: 112, meter: '4/4',
  melody: `G4:1 G4:1 G4:1 A4:1 G4:1 G4:1 D4:2 E4:1 D4:1 E4:1 F#4:1 G4:2 G4:2
    G4:1 G4:1 G4:1 A4:1 G4:1 G4:1 D4:2 E4:1 D4:1 E4:1 F#4:1 G4:2 G4:2
    D5:1 C5:1 B4:1 A4:1 B4:1 A4:1 G4:2 E4:1 D4:1 E4:1 F#4:1 G4:2 G4:2
    D4:1 D4:1 E4:1 F#4:1 G4:1 G4:1 A4:2 D5:1 C5:1 B4:1 A4:1 G4:2 C5:2 G4:4`,
  chords: `G:4 G:2 D:2 C:2 D:2 G:4 G:4 G:2 D:2 C:2 D:2 G:4
    G:2 D:2 G:1 D:1 G:2 C:2 D:2 G:4 G:2 D:2 G:2 D:2 G:2 D:2 G:2 C:2 G:4`,
  verses: [`Good King Wen- ces- las looked out / on the Feast of Ste- phen, /
    when the snow lay round a- bout, / deep and crisp and e- ven; /
    bright- ly shone the moon that night, / though the frost was cru- el, /
    when a poor man came in sight, / gath- 'ring win- ter fu- ~ el.`,
    `Hith- er, page, and stand by me, / if thou know'st it, tell- ing, /
    yon- der peas- ant, who is he? / Where and what his dwell- ing? /
    Sire, he lives a good league hence, / un- der- neath the moun- tain, /
    right a- gainst the for- est fence, / by Saint Ag- nes' foun- ~ tain.`,
    `Bring me flesh, and bring me wine, / bring me pine logs hith- er; /
    thou and I will see him dine / when we bear them thith- er. /
    Page and mon- arch, forth they went, / forth they went to- geth- er, /
    through the rude wind's wild la- ment / and the bit- ter weath- ~ er.`],
},
{
  id: 'we-three-kings', title: 'We Three Kings', credit: 'John Henry Hopkins Jr., 1857', bpm: 168, beat: 'eighth', meter: '6/8',
  melody: `B4:2 A4:1 G4:2 E4:1 F#4:1 G4:1 F#4:1 E4:3 B4:2 A4:1 G4:2 E4:1 F#4:1 G4:1 F#4:1 E4:3
    G4:2 G4:1 A4:2 A4:1 B4:2 B4:1 D5:1 C5:1 B4:1 A4:1 B4:1 A4:1 G4:2 F#4:1 E4:6
    F#4:2 A4:1 G4:2 G4:1 G4:2 D4:1 G4:2 E4:1 G4:3 G4:2 G4:1 G4:2 D4:1 G4:2 E4:1 G4:3
    G4:2 G4:1 A4:2 B4:1 C5:2 B4:1 A4:2 B4:1 G4:2 G4:1 G4:2 D4:1 G4:2 E4:1 G4:6`,
  chords: `Em:6 B7:3 Em:3 Em:6 B7:3 Em:3 G:3 D:3 G:3 G:3 Am:3 B7:3 Em:6
    D:3 G:3 G:3 C:3 G:3 G:3 G:3 C:3 G:3 G:3 D:3 C:3 D:3 G:3 G:3 C:3 G:6`,
  verses: [
    `We three kings of O- ri- ent are, / bear- ing gifts we tra- verse a- far, /
     field and foun- tain, moor and moun- ~ tain, / fol- low- ing yon- der star. /
     O ~ star of won- der, star of night, / star with roy- al beau- ty bright, /
     west- ward lead- ing, still pro- ceed- ing, / guide us to Thy per- fect light.`,
    `Born a King on Beth- le- hem's plain, / gold I bring to crown Him a- gain, /
     King for- ev- er, ceas- ing nev- ~ er, / o- ver us all to reign. /
     O ~ star of won- der, star of night, / star with roy- al beau- ty bright, /
     west- ward lead- ing, still pro- ceed- ing, / guide us to Thy per- fect light.`,
    `Frank- in- cense to of- fer have I; / in- cense owns a De- i- ty nigh. /
     Prayer and prais- ing, all men rais- ~ ing, / wor- ship Him, God on high. /
     O ~ star of won- der, star of night, / star with roy- al beau- ty bright, /
     west- ward lead- ing, still pro- ceed- ing, / guide us to Thy per- fect light.`,
  ],
},
{
  id: 'hark-herald', title: 'Hark! the Herald Angels Sing', credit: 'Felix Mendelssohn, 1840; words Charles Wesley, 1739', bpm: 108, meter: '4/4',
  melody: `D4:1 G4:1 G4:1.5 F#4:.5 G4:1 B4:1 B4:1 A4:1 D5:1 D5:1 D5:1.5 C5:.5 B4:1 A4:1 B4:2
    D4:1 G4:1 G4:1.5 F#4:.5 G4:1 B4:1 B4:1 A4:1 D5:1 A4:1 A4:1.5 F#4:.5 F#4:1 E4:1 D4:2
    D5:1 D5:1 D5:1 G4:1 C5:1 B4:1 B4:1 A4:1 D5:1 D5:1 D5:1 G4:1 C5:1 B4:1 B4:1 A4:1
    E5:1 E5:1 E5:1 D5:1 C5:1 B4:1 C5:2 A4:1 B4:.5 C5:.5 D5:1.5 G4:.5 G4:1 A4:1 B4:2
    E5:1.5 E5:.5 E5:1 D5:1 C5:1 B4:1 C5:2 A4:1 B4:.5 C5:.5 D5:1.5 G4:.5 G4:1 A4:1 G4:2`,
  chords: `G:4 G:3 D:1 G:2 D7:2 G:1 D:1 G:2 G:4 G:3 D:1 D:4 D:1 A7:1 D:2
    G:4 C:1 G:2 D:1 G:4 C:1 G:2 D:1 C:3 G:1 C:1 G:1 C:2 D:1 G:3 G:1 D:1 G:2
    C:3 G:1 C:1 G:1 C:2 D:1 G:3 G:1 D7:1 G:2`,
  verses: [
    `Hark! the her- ald an- gels sing, ~ / Glo- ry to the new- born King! /
     Peace on earth, and mer- cy mild, ~ / God and sin- ners re- con- ciled. /
     Joy- ful, all ye na- tions, rise, ~ / join the tri- umph of the skies; ~ /
     with th'an- gel- ic host pro- claim, / Christ is ~ born in Beth- le- hem. /
     Hark! the her- ald an- gels sing, / Glo- ry ~ to the new- born King!`,
    `Christ, by high- est heav'n a- dored, ~ / Christ, the ev- er- last- ing Lord, /
     late in time be- hold Him come, ~ / off- spring of a vir- gin's womb. /
     Veiled in flesh the God- head see; ~ / hail th'in- car- nate De- i- ty, ~ /
     pleased as man with men to dwell, / Je- sus, ~ our Em- man- u- el. /
     Hark! the her- ald an- gels sing, / Glo- ry ~ to the new- born King!`,
    `Hail the heav'n- born Prince of Peace! ~ / Hail the Sun of Right- eous- ness! /
     Light and life to all He brings, ~ / ris'n with heal- ing in His wings. /
     Mild He lays His glo- ry by, ~ / born that man no more may die, ~ /
     born to raise the sons of earth, / born to ~ give them sec- ond birth. /
     Hark! the her- ald an- gels sing, / Glo- ry ~ to the new- born King!`,
  ],
},
{
  id: 'away-in-a-manger', title: 'Away in a Manger', credit: 'tune Mueller, James R. Murray, 1887; anonymous words, 1885', bpm: 96, meter: '3/4', pickup: 1,
  melody: `A4:1 A4:1.5 G4:.5 F#4:1 F#4:1 E4:1 D4:1 D4:1 C#4:1 B3:1 A3:2 A3:1
    A3:1.5 B3:.5 A3:1 A3:1 E4:1 C#4:1 B3:1 A3:1 D4:1 F#4:2 A4:1
    A4:1.5 G4:.5 F#4:1 F#4:1 E4:1 D4:1 D4:1 C#4:1 B3:1 A3:2 A3:1
    G4:1.5 F#4:.5 E4:1 F#4:1 E4:1 D4:1 E4:1 B3:1 C#4:1 D4:2`,
  chords: 'D:1 D:3 D:3 G:3 D:3 A7:3 A7:3 D:3 D:3 D:3 D:3 G:3 D:3 A7:3 D:3 Em:2 A7:1 D:2',
  verses: [
    `A- way in a man- ger, no crib for a bed, the / lit- tle Lord Je- sus laid down His sweet head. The /
     stars in the sky ~ looked down where He lay, the / lit- tle Lord Je- sus, a- sleep on the hay.`,
    `The cat- tle are low- ing, the Ba- by a- wakes, but / lit- tle Lord Je- sus, no cry- ing He makes. I /
     love Thee, Lord Je- sus; look down from the sky and / stay by my cra- dle till morn- ing is nigh.`,
    `Be near me, Lord Je- sus; I ask Thee to stay close / by me for- ev- er and love me, I pray. Bless /
     all the dear chil- dren in Thy ten- der care, and / take us to heav- en to live with Thee there.`,
  ],
},
{
  id: 'angels-we-have-heard', title: 'Angels We Have Heard on High', credit: 'French carol tune Gloria; English James Chadwick, 1862', bpm: 104, meter: '4/4',
  melody: `B4:1 B4:1 B4:1 D5:1 D5:1.5 C5:.5 B4:2 B4:1 A4:1 B4:1 D5:1 B4:1.5 A4:.5 G4:2
    B4:1 B4:1 B4:1 D5:1 D5:1.5 C5:.5 B4:2 B4:1 A4:1 B4:1 D5:1 B4:1.5 A4:.5 G4:2
    D5:2 E5:.5 D5:.5 C5:.5 B4:.5 C5:2 D5:.5 C5:.5 B4:.5 A4:.5 B4:2 C5:.5 B4:.5 A4:.5 G4:.5 A4:1.5 D4:.5 D4:2
    G4:1 A4:1 B4:1 C5:1 B4:2 A4:2 B4:2 A4:2 G4:4`,
  chords: `G:4 D7:2 G:2 G:1 D:1 G:2 G:1 D7:1 G:2 G:4 D7:2 G:2 G:1 D:1 G:2 G:1 D7:1 G:2
    G:2 C:2 Am:2 D7:2 G:2 Em:2 D:4 G:2 C:2 G:2 D:2 G:2 D7:2 G:4`,
  verses: [
    `An- gels we have heard on high / sweet- ly sing- ing o'er the plains, / and the moun- tains in re- ply /
     ech- o- ing their joy- ous strains. / Glo- ~ ~ ~ ~ ~ ~ ~ ~ ~ ~ ~ ~ ~ ~ ~ ri- a, / in ex- cel- sis De- o, De- ~ o.`,
    `Shep- herds, why this ju- bi- lee? / Why your joy- ous strains pro- long? / What the glad- some tid- ings be /
     which in- spire your heav'n- ly song? / Glo- ~ ~ ~ ~ ~ ~ ~ ~ ~ ~ ~ ~ ~ ~ ~ ri- a, / in ex- cel- sis De- o, De- ~ o.`,
    `Come to Beth- le- hem and see / Him whose birth the an- gels sing; / come, a- dore on bend- ed knee /
     Christ the Lord, the new- born King. / Glo- ~ ~ ~ ~ ~ ~ ~ ~ ~ ~ ~ ~ ~ ~ ~ ri- a, / in ex- cel- sis De- o, De- ~ o.`,
  ],
},
{
  id: 'o-christmas-tree', title: 'O Christmas Tree', credit: 'German folk tune; words after Ernst Anschütz, 1824', bpm: 92, meter: '3/4', pickup: 1,
  melody: `D4:1 G4:.75 G4:.25 G4:1 A4:1 B4:.75 B4:.25 B4:1.5 B4:.5 A4:.5 B4:.5 C5:1 F#4:1 A4:1 G4:1.5
    D5:.5 D5:.5 B4:.5 E5:1.5 D5:.5 D5:.5 C5:.5 C5:1.5 C5:.5 C5:.5 A4:.5 D5:1.5 C5:.5 C5:.5 B4:.5 B4:1
    D4:1 G4:.75 G4:.25 G4:1 A4:1 B4:.75 B4:.25 B4:1.5 B4:.5 A4:.5 B4:.5 C5:1 F#4:1 A4:1 G4:1`,
  chords: 'D7:1 G:2 D7:1 G:3 Am:2 D7:1 D7:1 G:2 G:1 C:2 D7:3 D7:3 G:2 D7:1 G:2 D7:1 G:3 Am:2 D7:1 D7:1 G:1',
  verses: [
    `O Christ- mas tree, O Christ- mas tree! / How are thy leaves so ver- dant! / Not on- ly in the sum- mer time, /
     but e'en in win- ter is thy prime. / O Christ- mas tree, O Christ- mas tree, / how are thy leaves so ver- dant!`,
    `O Christ- mas tree, O Christ- mas tree! / Much plea- sure dost thou bring me! / For ev- 'ry year the Christ- mas tree /
     brings to us all both joy and glee. / O Christ- mas tree, O Christ- mas tree, / much plea- sure dost thou bring me!`,
  ],
},
{
  id: 'up-on-the-housetop', title: 'Up on the Housetop', credit: 'Benjamin Hanby, 1864', bpm: 120, meter: '4/4',
  melody: `D5:1 D5:.5 E5:.5 D5:1 B4:.5 A4:.5 G4:1 B4:1 D5:2 E5:1 E5:1 D5:1 B4:1 A4:1 D5:1 D5:2
    D5:1 D5:.5 E5:.5 D5:1 B4:.5 A4:.5 G4:1 B4:1 D5:2 E5:1 E5:.5 E5:.5 D5:.5 D5:.5 B4:1 A4:1 D5:1 G4:2
    C5:1 C5:1 E5:2 D5:1 D5:.5 D5:.5 B4:2 A4:1 C5:1 C5:2 B4:1 D5:.5 D5:.5 G4:1 B4:1
    D5:1 D5:.5 E5:.5 D5:1 B4:1 C5:1 D5:1 E5:2 D5:1 D5:.5 E5:.5 D5:.5 D5:.5 B4:1 A4:1 D5:1 G4:2`,
  chords: `G:4 G:4 C:2 G:2 D7:4 G:4 G:4 C:2 G:2 D7:2 G:2
    C:4 Bm7:4 Am7:4 G:4 G:2 G7:2 C:1 G:1 C#dim:2 G:4 Am7:1 D7:1 G:2`,
  verses: [
    `Up on the house- top ~ rein- deer pause, / out jumps good old San- ta Claus; /
     down through the chim- ney with lots of toys, / all for the lit- tle ones' Christ- mas joys. /
     Ho, ho, ho! Who would- n't go? / Ho, ho, ho! Who would- n't go? /
     Oh, up on the house- top, click, click, click, / down through the chim- ney with good Saint Nick.`,
    `First comes the stock- ing of lit- tle Nell; / oh, dear San- ta, fill it well; /
     give her a doll- ie that laughs and cries, / one that will o- pen and shut her eyes. /
     Ho, ho, ho! Who would- n't go? / Ho, ho, ho! Who would- n't go? /
     Oh, up on the house- top, click, click, click, / down through the chim- ney with good Saint Nick.`,
  ],
},
{
  id: 'first-noel', title: 'The First Noel', credit: 'English traditional; Davies Gilbert, 1823 and William Sandys, 1833', bpm: 112, meter: '3/4', pickup: 1,
  melody: `B4:.5 A4:.5 G4:1.5 A4:.5 B4:.5 C5:.5 D5:2 E5:.5 F#5:.5 G5:1 F#5:1 E5:1 D5:2 E5:.5 F#5:.5
    G5:1 F#5:1 E5:1 D5:1 E5:1 F#5:1 G5:1 D5:1 C5:1 B4:2 B4:.5 A4:.5
    G4:1.5 A4:.5 B4:.5 C5:.5 D5:2 E5:.5 F#5:.5 G5:1 F#5:1 E5:1 D5:2 E5:.5 F#5:.5
    G5:1 F#5:1 E5:1 D5:1 E5:1 F#5:1 G5:1 D5:1 C5:1 B4:2 B4:.5 A4:.5
    G4:1.5 A4:.5 B4:.5 C5:.5 D5:2 G5:.5 F#5:.5 E5:2 E5:1 D5:3 G5:1 F#5:1 E5:1 D5:1 E5:1 F#5:1 G5:1 D5:1 C5:1 B4:2`,
  chords: `G:1 G:3 D:3 C:3 G:3 C:3 Bm:3 C:1 G:1 D7:1 G:3 G:3 D:3 C:3 G:3 C:3 Bm:3 C:1 G:1 D7:1 G:3
    G:3 D:3 C:3 G:3 C:3 Bm:3 C:1 G:1 D7:1 G:2`,
  verses: [
    `The ~ first ~ No- ~ el the ~ an- gel did say / was to cer- tain poor shep- herds in fields as they lay; in ~ /
     fields ~ where ~ they lay ~ keep- ing their sheep, / on a cold win- ter's night ~ that was ~ so deep. /
     No- ~ el, ~ No- ~ el, No- ~ el, No- el, / born is the King ~ of Is- ~ ra- el.`,
    `They ~ look- ~ ed ~ up and ~ saw ~ a star / shin- ing in ~ the east, ~ be- yond ~ them far; and ~ /
     to ~ the ~ earth it ~ gave ~ great light, and ~ / so it con- tin- ued both day ~ and night. /
     No- ~ el, ~ No- ~ el, No- ~ el, No- el, / born is the King ~ of Is- ~ ra- el.`,
    `And ~ by ~ the ~ light of ~ that ~ same star / three ~ wise ~ men came ~ from coun- ~ try far; to ~ /
     seek ~ for a king was ~ their ~ in- tent, / and to fol- low the star ~ wher- ev- er it went. /
     No- ~ el, ~ No- ~ el, No- ~ el, No- el, / born is the King ~ of Is- ~ ra- el.`,
  ],
},
{
  id: 'god-rest-ye', title: 'God Rest Ye Merry, Gentlemen', credit: 'English traditional, printed c. 1760', bpm: 112, meter: '4/4', pickup: 1,
  melody: `E4:1 E4:1 B4:1 B4:1 A4:1 G4:1 F#4:1 E4:1 D4:1 E4:1 F#4:1 G4:1 A4:1 B4:3 E4:1
    E4:1 B4:1 B4:1 A4:1 G4:1 F#4:1 E4:1 D4:1 E4:1 F#4:1 G4:1 A4:1 B4:3 B4:1
    C5:1 A4:1 B4:1 C5:1 D5:1 E5:1 B4:1 A4:1 G4:1 E4:1 F#4:1 G4:1 A4:2 G4:1 A4:1
    B4:2 C5:1 B4:1 B4:1 A4:1 G4:1 F#4:1 E4:2 G4:.5 F#4:.5 E4:1 A4:2 G4:1 A4:1
    B4:1 C5:1 D5:1 E5:1 B4:1 A4:1 G4:1 F#4:1 E4:3`,
  chords: `Em:1 Em:4 Em:3 D:1 Em:1 D:1 Em:1 D:1 B:3 Em:1 Em:4 Em:3 D:1 Em:1 D:1 Em:1 D:1 B:4
    Am:4 Bm7:2 B7:2 Em:4 D:4 G:2 C:2 B7:4 Em:4 D:4 G:2 C:2 B7:4 Em:3`,
  verses: [
    `God rest ye mer- ry, gen- tle- men, let noth- ing you dis- may, re- / mem- ber Christ our Sav- ~ ior was born on Christ- mas Day, /
     to save us all from Sa- tan's pow'r when we were gone a- stray. / O ~ tid- ings of com- ~ fort and joy, com- fort and joy, /
     O ~ tid- ~ ings of com- ~ fort and joy.`,
    `From God our heav- en- ly Fa- ther a bless- ed an- gel came, and / un- to cer- tain shep- ~ herds brought tid- ings of the same, /
     how that in Beth- le- hem was born the Son of God by name. / O ~ tid- ings of com- ~ fort and joy, com- fort and joy, /
     O ~ tid- ~ ings of com- ~ fort and joy.`,
    `"Fear not," then said the an- ~ gel, "Let noth- ing you af- fright; this / day is born a Sav- ~ ior of a pure Vir- gin bright, /
     to free all those who trust in Him from Sa- tan's pow'r and might." / O ~ tid- ings of com- ~ fort and joy, com- fort and joy, /
     O ~ tid- ~ ings of com- ~ fort and joy.`,
  ],
},
{
  id: 'o-little-town', title: 'O Little Town of Bethlehem', credit: 'Lewis Redner, 1868 (St. Louis); words Phillips Brooks, 1868', bpm: 84, meter: '4/4', pickup: 1,
  melody: `A4:1 A4:1 A4:1 G#4:1 A4:1 C5:1 Bb4:1 D4:1 G4:1 F4:1 E4:.5 F4:.5 G4:1 C4:1 A4:3
    A4:1 A4:1 A4:1 D5:1 C5:1 C5:1 Bb4:1 D4:1 G4:1 F4:1 E4:.5 F4:.5 A4:1.5 G4:.5 F4:3
    A4:1 A4:1 A4:1 G4:1 F4:1 E4:2 E4:1 E4:1 D4:1 E4:1 F4:1 G4:1 A4:3
    A4:1 A4:1 A4:1 G#4:1 A4:1 C5:1 Bb4:1 D4:1 D5:1 C5:1 F4:1 A4:1.5 G4:.5 F4:3`,
  chords: `F:1 F:4 C7:2 Gm:2 F:2 C7:2 F:4 F:2 D7:2 C7:2 Gm:2 F:2 C7:2 F:4
    F:2 C7:1 F:1 A:4 Dm:2 Bb:2 A:3 F:1 F:4 C7:2 Gm:2 F:1 G7:1 F:1 C7:1 F:3`,
  verses: [
    `O / lit- tle town of Beth- le- hem, how still we ~ see thee lie! A- /
     bove thy deep and dream- less sleep the si- lent ~ stars go by. Yet /
     in thy dark streets shin- eth the ev- er- last- ing Light; the /
     hopes and fears of all the years are met in thee to- night.`,
    `For / Christ is born of Ma- ~ ry, and gath- ered ~ all a- bove, while /
     mor- tals sleep, the an- gels keep their watch of ~ won- d'ring love. O /
     morn- ing stars, to- geth- er pro- claim the ho- ly birth, and /
     prais- es sing to God the King, and peace to men on earth.`,
    `How / si- lent- ly, how si- lent- ly, the won- drous ~ gift is giv'n! So /
     God im- parts to hu- man hearts the bless- ings ~ of His heav'n. No /
     ear may hear His com- ing, but in this world of sin, where /
     meek souls will re- ceive Him still, the dear Christ en- ters in.`,
  ],
},
{
  id: 'auld-lang-syne', title: 'Auld Lang Syne', credit: 'Robert Burns, 1788; Scottish tune (for New Year’s Eve)', bpm: 84, meter: '4/4', pickup: 1,
  melody: `C4:1 F4:1.5 F4:.5 F4:1 A4:1 G4:1.5 F4:.5 G4:1 A4:1 F4:1.5 F4:.5 A4:1 C5:1 D5:3
    D5:1 C5:1.5 A4:.5 A4:1 F4:1 G4:1.5 F4:.5 G4:1 A4:1 F4:1.5 D4:.5 D4:1 C4:1 F4:3`,
  chords: 'C7:1 F:4 C7:4 F:4 Bb:4 F:4 C7:4 Bb:2 C7:2 F:3',
  verses: [`Should auld ac- quain- tance be for- got, / and nev- er brought to mind? /
    Should auld ac- quain- tance be for- got, / and days of auld lang syne?`],
},
];
})(typeof window !== 'undefined' ? window : globalThis);
