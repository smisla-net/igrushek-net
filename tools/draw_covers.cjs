/**
 * Source artwork for the inline game shelf, in 100-unit drawing coordinates.
 * Run locally with Node >=22 and sharp 0.35.6. The bot serves only the JPEGs.
 *     node tools/draw_covers.cjs
 *     node tools/draw_covers.cjs --check
 * Both commands also write contact sheets at two sizes to work/covers/.
 */
const fs = require("node:fs");
const path = require("node:path");
const sharp = require("sharp");

const art = path.join(__dirname, "..", "app", "art");
const output = path.join(art, "covers");
const proofs = path.join(__dirname, "..", "work", "covers");
const index = Object.keys(require(path.join(art, "icons.json")));
const { light, print } = require(path.join(art, "colors.json"));
const K = light.ink, W = print.paper, R = light.red, BG = light.tint;
const H = "url(#dots)", N = "none";
const icons = {};

const attrs = (f, s, w) => 'fill="' + f + '" stroke="' + s + '" stroke-width="' + w + '"';
const p = (d, f = K, s = N, w = 0) => '<path d="' + d + '" ' + attrs(f,s,w) + '/>';
const line = (d, s = K, w = 4) => p(d,N,s,w);
const form = (d, f = W, w = 4) => p(d,f,K,w);
const oval = (x,y,rx,ry,f = K,w = 0,s = K) =>
  '<ellipse cx="'+x+'" cy="'+y+'" rx="'+rx+'" ry="'+ry+'" '+attrs(f,s,w)+'/>';
const dot = (x,y,r,f = K,w = 0) => oval(x,y,r,r,f,w);
const box = (x,y,w,h,r,f = W,sw = 4) =>
  '<rect x="'+x+'" y="'+y+'" width="'+w+'" height="'+h+'" rx="'+r+'" '+attrs(f,K,sw)+'/>';
const g = (transform, content) => '<g transform="'+transform+'">'+content+'</g>';
const pose = (x,y,content,angle = 0,scale = 1) => g('translate('+x+' '+y+') rotate('+angle+') scale('+scale+')',content);
const tilt = (angle, content) => g('rotate('+angle+' 50 50)', content);
const repeat = (items, draw) => items.map(draw).join("");

// Print-shop accents and the studio's asymmetric smile, adapted to toy faces.
const star = (x,y,r = 8,f = K) => pose(x,y,p("M0-10Q1-1 9 0Q1 1 0 10Q-1 1-9 0Q-1-1 0-10",f),8,r/10);
const jets = (x,y,angle = 0) => pose(x,y,p("M0 0L-2-13 4-12ZM5 3L13-8 17-3Z", R),angle);
const beam = (x,y,a,l=1) => pose(x,y,p("M-2 0L-4-14 3-13 1 0Z"),a,l);
function face(x, y, scale = 1, color = K, wink = false, angle = -10) {
  const eyes = oval(-6,-4,2.85,6,color) +
    (wink ? line("M3-3Q7-10 11-5",color,3.8) : oval(6,-4,2.85,6,color));
  return pose(x,y,eyes + p("M-14 3Q0 12 14 2Q10 15 0 15Q-10 15-14 3",color),angle,scale);
}
const heart = (x,y,s,f) => pose(x,y,p("M0 12C-29-6-7-18 0-7C7-18 29-6 0 12Z",f),0,s);
const xmark = (x,y,s,f = R,angle = 0) => pose(x,y,
  form("M-26-15L-15-26 0-10 15-26 26-15 10 0 26 15 15 26 0 10-15 26-26 15-10 0Z",f),angle,s);
const water = (y) => pose(0,y,line("M9 0Q19 7 29 0Q39 7 49 0Q59 7 69 0Q79 7 89 0",K,5));

// Naval broadside. The ferry in the second series is drawn bow-on.
icons.fleet =
  jets(85,35,28) + line("M33 40V10",K,4) +
  form("M33 10L54 17 33 24Z",R,3) +
  box(25,30,30,24,3) + box(39,41,30,17,3) +
  line("M63 45L82 37",K,7) + line("M33 37H40",K,4) +
  form("M9 52H68L93 46 80 76 19 76Z",R,4.5) +
  p("M17 69H72L88 56 79 75H19Z",H) +
  dot(25,61,3.3,K) + dot(36,61,3.3,K) + face(63,62,.72) + water(76) +
  line("M24 86Q33 92 42 86Q51 92 60 86Q69 92 78 86",K,4.5);

icons.ttt =
  tilt(9, dot(65,60,26,W,5) + dot(65,60,11,BG,4)) +
  pose(37,39,form("M-29-17L-18-29 0-11 17-29 29-18 11 0 29 18 17 30 0 12-17 30-29 19-11 0Z",R,4.6) +
    face(0,-1,.6,K,false,0),-10) + star(79,18,10) + star(17,78,8,R);

icons.wave = jets(26,24,-40) +
  form("M7 53Q22 57 33 30Q43 9 62 10Q74 10 85 20L94 23 89 34 69 30Q53 29 57 44L57 71 33 72Q13 77 7 53Z",W) +
  tilt(-8, form("M7 58C28 64 27 23 55 22C72 21 81 32 86 45C73 36 58 46 65 57Q71 67 91 64C79 84 27 103 7 58Z",R)) +
  line("M10 49Q20 48 26 33",K,3) + p("M12 66Q34 88 81 71Q44 100 12 66",H) +
  face(44,56,1.25,K,true) + star(88,52,7);

icons.rps = tilt(-16,
  form("M47 63Q17 30 34 7L56 57Z",W) +
  form("M45 57L75 10Q84 34 54 66Z",W) +
  line("M51 58L35 74M52 58L65 74",K,13) +
  dot(32,73,15,R,4) + dot(32,73,6,W,3.5) + dot(68,76,15,R,4) + dot(68,76,6,W,3.5) +
  dot(51,53,7,K) + dot(51,53,3,W) +
  p("M35 17L49 47 40 37Z",H)) +
  jets(40,24,-30) + star(85,41,9);

icons.chess =
  form("M21 82Q21 63 42 49L30 53Q25 54 20 49L14 41 38 19 38 7 49 15C78 16 87 37 81 81Z",K) +
  form("M30 78Q32 66 45 57C58 48 54 39 47 41L28 53Q22 57 17 49L13 42 38 18 38 7 50 17C77 24 58 57 76 78Z",W) +
  line("M65 26L72 26M70 37L79 37M70 48L80 48",W,3) +
  p("M46 55C60 48 56 42 52 40Q64 63 42 78H29Z",H) +
  oval(39,29,3.3,5) + dot(22,43,2.5) +
  box(23,74,58,14,5,R,4.5) + line("M20 90H85",K,5) + star(17,17,10,R);

icons.radio = tilt(-10,
  box(28,11,9,32,4,K) + box(52,27,15,12,3,R) +
  box(18,37,61,57,9,K) + box(16,33,59,57,9,R) +
  box(23,39,45,26,7,K,0) + face(46,51,.89,W,true) +
  line("M29 73H47M29 81H47",K,4) + dot(60,76,6,W,3) +
  line("M53 8Q64 12 66 20M65 2Q79 7 82 21",K,4.5) +
  line("M46 16Q51 17 54 21",R,4.5));

icons.clues = tilt(12,
  form("M35 72Q35 64 27 53C5 16 70-9 78 34Q80 49 67 60L63 72Z",R,4.7) +
  p("M29 52Q63 66 75 31Q80 45 65 61L61 70H37Z",H) + face(49,37,1.55) +
  box(34,69,30,10,4) + box(37,78,24,9,4) + box(42,87,14,4,2,K)) +
  beam(18,25,-54) + beam(79,16,40) + star(13,56,9) + star(86,53,9);

icons.four = tilt(-6,box(10,31,82,56,7,K) + box(8,27,82,56,7,K) +
  repeat([20,39,58,77], (x,i) => dot(x,56,7.3,R) + dot(x,38,7,W) + dot(x,73,7,W)) +
  line("M19 56H77",R,4) +
  line("M58 6V20M51 13L58 20 65 13",R,5)) + star(83,15,7);

function cartridge(x,y,angle) {
  return pose(x,y,form("M-11 0V-14Q-10-25 0-35Q10-25 11-14V0Z",R) +
    box(-12,-6,24,34,2) + face(0,9,.65,K,false,0) + box(-14,23,28,7,2,K),angle);
}
icons.bullets = cartridge(22,56,-15) + cartridge(78,56,15) +
  cartridge(50,41,0) + jets(27,19,-50) + star(71,16,8);

icons.mines = line("M56 39C58 23 54 12 77 20",K,5) +
  pose(79,18,p("M-8-4L-17-10-5-9-4-20 3-10 14-15 11-3 22 2 8 6 8 17-2 10-11 17-9 5-22 1Z",R)) +
  tilt(19,box(34,15,26,16,3,R,4) + dot(47,56,33,K,4) +
    face(48,54,1.54,W,true,-26) + line("M23 52Q24 39 35 34",W,3.3) +
    p("M25 74Q54 87 73 59Q57 99 25 74",R)) + star(12,21,8);


function checker(x,y,color,angle=0,scale=1) {
  const rim = color === K ? W : K;
  return pose(x,y, form("M-34-2V10C-34 29 34 29 34 10V-2Z",K) +
    oval(0,-2,34,16,color,4) + oval(0,-2,22,8,N,2.8,rim) +
    line("M-25 12V16M-16 15V19M-7 17V20",W,2.8),angle,scale);
}
const crown = form("M-19 10L-26-16-9-7 0-23 10-7 26-16 19 10Z",R) +
  line("M-15 3H15",K,3.5);
icons.draughts = checker(50,68,W,-8,1.12) + pose(45,30,crown,-8,1.1) + star(83,42,8);

function card(x,y,angle,color,emblem) {
  return pose(x,y, box(-21,-29,46,64,6,K) + box(-23,-32,46,64,6,color) + emblem,angle);
}
icons.pairs = card(34,45,-14,W,heart(-3,0,1.05,R)) +
  card(66,55,17,R,heart(0,0,1.2,W)) + star(73,9,9) + star(30,88,8,R);

// A set of contrasting corner pieces for the two larger tic-tac-toe boards.
const four = "M7 15V-15H3L-12 5H13";
const five = "M10-15H-9L-11 0C2-8 14-2 10 9C7 17-8 17-11 9";
const tile = (x,y,n,color,angle) => pose(x,y,
  box(-27,-26,60,59,9,K) + box(-30,-30,60,59,9,color,4.4) +
  line(n, color === K ? W : K,7),angle);
icons.tttfour = tile(55,43,four,R,11) + dot(27,72,17,W,4) + dot(27,72,7,BG,3.8) + star(13,29);
icons.tttfive = tile(44,45,five,W,-10) + xmark(77,75,.71,R,-6) + star(85,24,9,R);

icons.gomoku = tilt(-5,
  line("M17 9V91M33 9V91M50 9V91M67 9V91M83 9V91M9 17H91M9 33H91M9 50H91M9 67H91M9 83H91",K,2.1) +
  repeat([17,33,50,67,83],x=>dot(x,100-x,8.6,R,2.8)) +
  dot(33,33,8.3) + dot(33,50,8.3) + dot(67,67,8.3) + dot(50,83,8.3) +
  line("M12 88L88 12",W,2.5));

icons.echo = p("M0 25L51 32 41 34 11 31ZM3 62L36 56 47 58 12 68Z",K) +
  line("M22 45H53",R,6) +
  dot(8,45,3.4,R) + xmark(64,45,1.12,R,9) + face(64,44,.62,K,false,10) +
  p("M21 10L41 18 21 14ZM16 76L37 67 27 76Z",R);
icons.misere = tilt(-14,
  dot(50,50,39,W,4.5) +
  repeat([26,50,74],x=>xmark(x,50,.36,K)) +
  form("M23 19L31 13 78 80 68 86Z",R,3.5));

icons.giveaway = tilt(-10,
  checker(50,62,R,0,1.1) +
  form("M44 53L54 52V86L44 86Z",W) +
  form("M49 43C40 16 20 13 22 32Q24 44 49 43C65 8 82 19 75 33Q72 45 49 43Z",R) +
  line("M37 33L49 43 62 33",K,3.2) + dot(49,43,8,W,4)) +
  star(94,36,9) + star(13,26,6,R);

icons.pool = checker(31,36,K,-17,.86) + checker(63,72,W,7,.86) +
  line("M58 17Q83 16 86 43M75 37L86 45 94 33",R,6) +
  p("M9 71L27 62 18 71Z",R);
icons.reversi = tilt(-21, dot(50,50,28,K,4.5) +
  form("M50 22Q41 49 50 78A28 28 0 0 0 50 22Z",W,3) +
  line("M13 40A39 39 0 0 1 77 21M77 6V21H62",R,6.5) +
  line("M87 60A39 39 0 0 1 23 79M23 94V79H38",K,6.5));

icons.boxes = tilt(6,
  form("M18 28H76V83H18Z",W,5) + box(21,31,52,49,0,H,0) +
  dot(18,28,7) + dot(18,83,7) + dot(76,83,7) + dot(76,28,7)) +
  pose(46,54,form("M0 0L-10-17V-54Q-10-61-3-61H3Q10-61 10-54V-17Z",R) +
    form("M0 0L-10-17H10Z",W,3) +
    line("M-9-48H9M0-46V-20",K,3.2),42);

function key(x,y,a,c) {
  return pose(x,y,form("M-6 0H6V20H16V30H7V35H15V48H-6Z",c) +
    dot(0,-10,18,c,4) + dot(0,-10,6,BG,3.6),a);
}
icons.keys = key(62,39,46,W) + key(36,39,-41,R) + star(87,79,8) + star(14,54,7,R);

icons.auction = pose(40,42,
  box(-4,-5,58,12,5,W,4) + box(-15,-18,32,36,5,R) +
  box(-18,-25,38,10,4,K) + box(-18,15,38,10,4,K) + face(1,-2,.78,K,true,0),-34) +
  box(34,80,53,9,3,R) + jets(25,77,-73) + star(82,48,10);

const rope = form("M-4 43H104V59H-4Z",W) +
  repeat([0,14,28,42,56,70,84],x=>pose(x,0,line("M0 44L9 58",K,3.2)));
icons.tug = tilt(-10,
  rope + form("M44 48L34 85 49 77 59 83 62 46Z",R) +
  form("M44 35H61L65 56 45 63Q36 57 44 35Z",R) +
  line("M45 43L60 48",K,3.3) +
  line("M36 24H6M18 14L6 24 18 34M65 24H95M83 14L95 24 83 34",K,6));

const one = "M-9-9L2-15V15M-9 15H11";
const two = "M-11-7C-9-21 13-16 10-5Q10 0-11 15H11";
const three = "M-10-10C-6-20 18-15 2-1C20 2 10 22-10 12";
function number(path,x,y,s=.62,c=K) {
  return pose(x,y,line(path,c,6.6),0,s);
}
icons.cipher = tilt(-7,
  line("M28 50V30C28 2 72 2 72 30V50",K,15) +
  line("M28 50V30C28 2 72 2 72 30V50",W,6) +
  box(9,40,82,50,9,R,4.5) +
  repeat([27,50,73],(x,i)=>box(x-11,50,22,31,3,W,3.2) + number([one,two,three][i],x,66,.54)));

const flame = form("M50 3C48 21 20 29 25 49L15 38C0 82 32 95 50 95C78 95 97 74 84 32L72 46Q74 20 50 3Z",R,4.4);
icons.elements = tilt(7,flame +
  form("M52 47C49 59 29 67 32 81Q35 93 51 95C78 92 71 66 52 47Z",W,3.8) +
  line("M40 79Q41 85 48 86",K,3)) + star(16,15,9);

icons.letters = tilt(-6,
  form("M50 58L61 48 90 78Q95 84 88 89Q82 95 78 90Z",R,4.5) +
  dot(39,39,30,K,4) + dot(39,39,24,W) +
  line("M27 51L39 25 51 51M32 43H46",K,6.4)) +
  star(75,22,9,R) + star(14,80,8);

icons.nim = tilt(20, box(45,36,10,58,2,W) + pose(27,0,flame,0,.46) +
  oval(50,41,9,12,K) + line("M46 38L47 35",W,2.4)) +
  jets(77,31,36) + star(30,22,10,K) + star(32,44,6,R) +
  pose(23,58,box(-4,-6,8,35,2,K) + oval(0,-7,7,8,K),-12);

icons.bluff = tilt(-11,
  form("M13 33L51 12Q54 10 59 13L91 32 91 68 55 90 13 70Z",K,5) +
  form("M13 33L51 12Q54 10 59 13L91 32 54 52Z",W) +
  form("M54 52L91 32V68L54 90Z",R) +
  oval(53,31,9,5,R) + pose(34,60,g("skewY(25)",face(0,0,1.02,W,true,0))) +
  repeat([0,1,2],i=>oval(63+i*9,75-i*14,3.4,3.8,K))) +
  star(86,10,8) + star(7,79,8,R);

const spade = p("M0-17C-44 14-9 17-3 7L-7 17H7L3 7C9 17 44 14 0-17Z",K);
icons.twenty = card(34,45,-18,R,spade) + card(67,53,15,W,
  number(two,-9,-1,.68) + number(one,10,-1,.68) + heart(-15,-22,.34,R) + heart(15,22,.34,R));

icons.unique = tilt(10, pose(47,27,crown,0,.95) +
  form("M21 56L43 44H59V78H72V90H22V78H38V62L27 68Z",W,4.6) +
  p("M51 47H57V79H51Z",H)) + star(84,57,12,R) + star(19,31,8);

icons.balloon = tilt(-14, line("M51 55C29 88 79 79 48 98",K,3.6) +
  form("M40 74L50 58 59 74Z",R,4.1) +
  form("M48 65C13 62 4 5 48 5C91 5 88 59 48 65Z",R,4.5) +
  p("M25 46Q53 67 76 33Q69 80 25 46Z",H) +
  line("M27 28Q28 20 34 17",W,3.8) + face(51,36,1.35,K,true)) +
  star(80,12,10) + star(84,49,6) + star(13,69,8,R);

icons.capture = tilt(-7, line("M47 42V7",K,4) +
  form("M47 6Q57 0 67 6Q77 12 85 6L80 25Q71 32 62 26Q53 20 47 25Z",R,3.5) +
  form("M28 89V38H68V89Z",R) + form("M39 89V73A9 9 0 0 1 57 73V89Z",K) +
  repeat([8,61],x=>pose(x,0,
    form("M0 33H8V42H20V33H28V54L24 59 27 89H1L4 59 0 54Z",W,3.8) +
    line("M4 55H24M14 66V74",K,4))) +
  face(47,49,.63,K,true,0) + line("M5 90H92",K,4.5)) + star(21,16,9,R);

icons.courier = tilt(-7,
  box(32,18,39,33,2,W) + box(46,18,10,15,0,K,0) +
  dot(24,72,15,K) + dot(24,72,6,W) + dot(80,72,15,K) + dot(80,72,6,W) +
  form("M15 60V49H74L66 18H77L91 56Q72 48 63 74H45Q36 53 15 60Z",R) +
  face(54,59,.52,K,true,0) + line("M64 18H79",K,6) +
  dot(83,35,6,W,3.5) + line("M24 26H14M22 36H5",K,4));

icons.trail = tilt(6, dot(50,50,39,W,4.4) +
  repeat([0,90,180,270],a=>tilt(a,line("M50 15V21",K,4.6))) +
  tilt(27,form("M50 53L37 50 50 17 63 50Z",R) + form("M50 83L37 50 63 50Z",K) +
    dot(50,50,6,W,3))) +
  star(84,17,11,R) + jets(13,79,-121);

icons.dig = tilt(-7,
  form("M13 76L45 13 84 76Z",W) + form("M45 13L52 76H84Z",R) +
  form("M21 57H50L52 61H21Z",K,0) + line("M28 44H48",K,3.4) +
  form("M28 76V68Q32 61 38 68V76Z",K) +
  line("M6 77H91",K,5)) +
  pose(74,41,box(-5,-9,10,59,3,R) +
    form("M-27 3Q-21-14 0-14Q21-14 27 3Q0-6-27 3Z",K),31) +
  star(16,22,10,R);

icons.ferry = box(44,7,12,16,2,K) + box(25,22,50,20,4,R) +
  form("M14 56L20 35H80L86 56Z",W) +
  box(27,41,46,10,3,K,0) +
  form("M13 62L50 52 87 62 77 83H23Z",R,4.5) +
  p("M50 55L84 64 76 81H50Z",H) + line("M50 55V81",K,3.5) +
  dot(32,66,3.5) + dot(68,66,3.5) + water(81) + star(16,15,9);

function point(x,y,v) {
  return pose(x,y,form("M0-27L8-9 29-7 13 7 17 26 0 16-18 27-14 7-29-7-9-10Z",v,4));
}
icons.stars = line("M18 72L47 45 82 21 85 72 17 29",K,4) +
  dot(18,72,7,R,3) + dot(82,21,7,W,3) + dot(85,72,7,W,3) + dot(17,29,7,W,3) +
  tilt(-10,point(50,50,R) + face(50,50,.66,K,true)) +
  star(39,12,7,R) + star(59,85,10);

icons.fifth = tilt(10,
  form("M24 20L71 11 78 70 22 79Z",R,4) +
  form("M17 14H74V69H17Z",W,4.3) +
  line("M54 57V26H42C29 26 29 43 42 43H53M45 43L34 57",K,6.8)) +
  repeat([13,30,47,64,81],(x,i)=>line("M"+x+" 88h10",i===4 ? R : K,5)) +
  jets(80,29,7);

icons.fake = tilt(-10,form("M17 15H79V29H91V76Q91 86 81 86H27Q17 86 17 76Z",W,4.3) +
  line("M79 22V76Q79 86 87 84",K,4) +
  line("M28 27H67M28 39H43M28 49H43M28 59H43M28 70H67",K,4.8) +
  box(51,37,19,23,1,K,0)) +
  pose(65,51,dot(0,0,25,R,4.4) + line("M-10-10L10 10M10-10L-10 10",W,6.5),-10);


icons.slide = tilt(-7,
  box(12,10,78,78,6,K) +
  box(16,14,33,33,4,W,0) + number(one,33,31,.63) +
  box(53,14,33,33,4,W,0) + number(two,70,31,.63) +
  box(16,51,33,33,4,R,0) + number(three,33,68,.63) +
  line("M56 67H79M70 58L79 67 70 76",W,4.8));

icons.sudoku = tilt(6,
  box(14,17,70,70,5,W,4.4) +
  line("M49 17V87M14 52H84",K,3.8) +
  number(three,32,34,.66) + number(two,32,69,.66) + number(one,66,69,.66)) +
  pose(73,28,box(-19,-19,38,38,5,R,4.1) + number(four,0,0,.79),-12);

icons.snake =
  line("M12 63V81H75Q84 81 84 69V62Q84 51 71 51H32Q17 51 17 38V30Q17 17 35 17H51",K,21) +
  line("M12 63V81H75Q84 81 84 69V62Q84 51 71 51H32Q17 51 17 38V30Q17 17 35 17H51",R,13) +
  pose(51,17,box(-7,-13,26,26,7,R,4)+dot(11,-6,3.1)+dot(11,6,3.1)) +
  line("M29 81H30M43 81H44M32 51H33M46 51H47M32 17H33",K,5.5) +
  pose(88,16,form("M0-2C-6-8-15 1-8 10Q0 18 8 10C15 1 6-8 0-2Z",R,3) +
    p("M-1-5Q1-15 10-14Q11-5-1-5",K));

icons.merge = tilt(-6,
  pose(30,29,box(-19,-19,38,38,5,W) + number(two,0,0,.76),-7) +
  pose(69,31,box(-19,-19,38,38,5,W) + number(two,0,0,.76),10) +
  pose(48,68,box(-23,-23,46,46,6,R) + number(four,0,0,1),4)) +
  jets(19,67,-114) + jets(77,62,86);

icons.pipes = form("M15 76V36Q15 18 34 18H62Q80 18 80 36V46H59V39H37V76Z",W,4.5) +
  p("M19 39V70H28V40L51 23H38Q19 21 19 39Z",H) +
  box(8,69,36,12,2,R) + box(53,38,33,12,2,R) +
  form("M70 56Q52 77 61 85Q70 93 79 85Q88 77 70 56Z",R,4) +
  line("M65 79Q65 82 69 83",W,2.5) + star(94,23,10) + star(8,10,8,R);

async function jpeg(shapes) {
  // Overscan the nominal viewBox, then centre each silhouette optically.
  const svg = '<svg xmlns="http://www.w3.org/2000/svg" width="900" height="900" viewBox="-25 -25 150 150">' +
    '<defs><pattern id="dots" width="3.5" height="3.5" patternUnits="userSpaceOnUse" patternTransform="rotate(-28)">' +
    dot(1.75,1.75,.8) + '</pattern></defs><g stroke-linecap="round" stroke-linejoin="round">' +
    shapes + '</g></svg>';
  const crop = await sharp(Buffer.from(svg)).trim({ threshold: 1 }).png().toBuffer();
  const stamp = await sharp(crop).resize(210, 210, { fit: "inside" }).png().toBuffer();
  return sharp({create:{width:256,height:256,channels:3,background: BG}})
    .composite([{input:stamp}]).jpeg({ quality:93, chromaSubsampling:"4:4:4" }).toBuffer();
}

async function sheet(images, size, cols) {
  const gap = 8, step = size + gap;
  const layout = await Promise.all(images.map(async (item, i) => ({
    top: gap + step * Math.floor(i / cols), left: gap + step * (i % cols),
    input: await sharp(item).resize(size).png().toBuffer()
  })));
  const create = { width: cols * step + gap, height: Math.ceil(images.length / cols) * step + gap,
    channels: 3, background: light.paper };
  await sharp({create}).composite(layout).png().toFile(path.join(proofs,"sheet-" + size + ".png"));
}

async function main() {
  const check = process.argv.includes("--check");
  const previews = [];
  fs.mkdirSync(proofs, {recursive:true});
  if (!check) fs.mkdirSync(output, {recursive:true});
  for (const name of index) {
    if (!icons[name]) throw Error("Missing drawing for " + name);
    const data = await jpeg(icons[name]);
    if (data.length > 200000) throw Error(name + " exceeds 200 KB");
    const target = path.join(output,name + ".jpg");
    if (!check) fs.writeFileSync(target,data);
    else if (!data.equals(fs.readFileSync(target))) throw Error("Stale image for " + name);
    previews.push(data);
  }
  await sheet(previews,160,9);
  await sheet(previews,52,9);
  console.log((check ? "Verified " : "Drew ") + previews.length + " game covers in " + output);
}
main().catch(error => { console.error(error); process.exitCode = 1; });
