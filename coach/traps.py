"""Opening traps: how to set them, why they work, how to avoid them, and where they came up in the user's games.

Every line, bait and safe reply was checked with Stockfish 19 (see tests/test_traps.py).
"""
import re
from functools import lru_cache

import chess

from .openings import move_idea

# side: who sets the trap. bait: ply of the losing move. safe: sound replies instead of the bait.
# worst: lowest engine score (centipawns, for the trap setter) on the way to the bait, if the opponent plays well. notes: {ply: text} for the key moves.
# order: name of the main move order; orders: other openings [(name, first moves, {ply: text})] that reach the same position.
# branches: [(moves up to and including the opponent's other move, answer, text)], for any of the orders.
TRAPS = [
    dict(id="icbm", name="Intercontinental Ballistic Missile Gambit", alias="ICBM Gambit", opening="Tennison Gambit",
         side="white", bait=10, line="e4 d5 Nf3 dxe4 Ng5 Nf6 d3 exd3 Bxd3 h6 Nxf7 Kxf7 Bg6+ Kxg6 Qxd8", worst=-176,
         safe=["Nc6", "e6", "Nbd7"],
         about="White gives up a pawn to clear the d-file, so that the two queens face each other with only the bishop on d3 in "
               "between. When Black kicks the knight with ...h6, the knight sacrifices itself on f7 to drag the king away from the "
               "queen, and the bishop leaves the d-file with check. The king cannot protect the queen any more.",
         avoid="Do not hit the knight with ...h6 while the queens face each other. Protect the queen's file first, for example with "
               "...Nc6 or ...e6, and you are simply a pawn up.",
         notes={7: "Offers to trade off the e4 pawn: the point is to open the d-file for the queen.",
                9: "Takes back, and now only this bishop stands between the two queens. If it moves away with check, the queen on d8 falls.",
                10: "The natural kick, and the losing move: it ignores that the bishop on d3 can move away with check.",
                11: "Sacrifices the knight, forking queen and rook. Black's king is the only piece that can take.",
                13: "The missile: the bishop gives itself up with check and uncovers the queen on d1 against the queen on d8.",
                15: "Wins the queen for a knight and a bishop."},
         order="1. e4 first",
         orders=[("1. Nf3 first", "Nf3 d5 e4 dxe4 Ng5", {
             1: "The sneaky order. It invites 1...d5, and it takes the reply ...e5 out of the game, because the knight would simply take that pawn.",
             2: "The most natural answer, and the one you hope for.",
             3: "Now offers the pawn. This is the Tennison Gambit, the same position as after 1. e4 d5 2. Nf3.",
             4: "Accepts the pawn and hits the knight.", 5: "Attacks the pawn on e4. From here both move orders are identical."})],
         branches=[
             ("e4 e5", "Nf3", "No ICBM here: it needs a black pawn on d5. Play a normal opening such as the Italian Game, where the Fried Liver "
              "and Légal's Mate are waiting. Or start with 1. Nf3 next time."),
             ("e4 c5", "Nf3", "The Sicilian. The trap is off, so play normal chess."),
             ("Nf3 e5", "Nxe5", "Just takes a pawn for nothing. That is why 1. Nf3 is a good way in."),
             ("Nf3 Nf6", "d4", "The trap is off, because ...d5 did not come. You have lost nothing: continue with d4 or c4 and a normal game."),
             ("Nf3 c5", "e4", "This is a normal Sicilian now."),
             ("Nf3 d5 e4 e6", "exd5", "Black declines. This is an Exchange French, about equal."),
             ("Nf3 d5 e4 c6", "Nc3", "Black declines. This is a normal Caro-Kann."),
             ("Nf3 d5 e4 Nf6", "e5", "Black declines. Push the pawn and win time against the knight: White is better."),
             ("Nf3 d5 e4 d4", "c3", "Black pushes past. Attack the pawn at once: White is better."),
             ("e4 d5 Nf3 dxe4 Ng5 e5", "h4", "One of Black's best answers. It protects the pawn's advance and leaves White a pawn down. h4 keeps the knight on g5; "
              "do not hope for the trap here."),
             ("e4 d5 Nf3 dxe4 Ng5 Bf5", "Nc3", "Protects e4 with the bishop. Attack the pawn again; White is a little worse, but the game goes on."),
             ("e4 d5 Nf3 dxe4 Ng5 f5", "Bc4", "A mistake. The bishop aims at f7 and g8, and White is already fine."),
             ("e4 d5 Nf3 dxe4 Ng5 Nf6 d3 h6", "Nxe4", "Kicks too early for the trap: the d-file is still closed, so 5. Nxf7 would just lose a knight. "
              "Take the pawn back and the game is about equal."),
             ("e4 d5 Nf3 dxe4 Ng5 Nf6 d3 Bg4", "Qd2", "A strong answer that attacks your queen. Step aside; Black is better."),
             ("e4 d5 Nf3 dxe4 Ng5 Nf6 d3 exd3 Bxd3 g6", "Nxf7", "The same trick still works: after 6...Kxf7 7. Bxg6+ the queen on d8 falls."),
             ("e4 d5 Nf3 dxe4 Ng5 Nf6 d3 exd3 Bxd3 Nc6", "O-O", "The best defence: now the knight protects the queen. Castle and play on a pawn down with "
              "active pieces.")]),
    dict(id="fried-liver", name="Fried Liver Attack", opening="Italian Game, Two Knights Defence", side="white", bait=10,
         line="e4 e5 Nf3 Nc6 Bc4 Nf6 Ng5 d5 exd5 Nxd5 Nxf7 Kxf7 Qf3+ Ke6 Nc3", worst=12, safe=["Na5", "b5", "Nd4"],
         about="Knight and bishop aim at f7, the square only the king protects. If Black takes back on d5 with the knight, White "
               "sacrifices on f7 and chases the king into the centre, where it must stay to protect the knight on d5.",
         avoid="After 5. exd5 do not take back at once. Play ...Na5, which hits the bishop on c4 and gives a pawn for quick development.",
         notes={10: "Looks natural, but the knight on d5 will be pinned against a king forced into the open.",
                11: "Sacrifices the knight to pull the king out.", 13: "Checks the king and attacks the knight on d5 at once.",
                14: "The only way to keep the knight protected, but the king is now in the middle of the board.",
                15: "Adds another attacker to d5. White has strong play for the piece, though no immediate win: you have to keep attacking."}),
    dict(id="legal", name="Légal's Mate", opening="Philidor Defence", side="white", bait=10,
         line="e4 e5 Nf3 d6 Bc4 Bg4 Nc3 g6 Nxe5 Bxd1 Bxf7+ Ke7 Nd5#", worst=30, safe=["dxe5", "Be6"],
         about="Black pins the knight on f3 to the queen, but the pin is not absolute: the knight may move if checkmate follows. If Black "
               "grabs the queen, three minor pieces mate the king.",
         avoid="When a pinned piece moves anyway, ask why before taking the queen. Here ...dxe5 loses only a pawn. Better still, develop "
               "with ...Nf6 or ...Nc6 earlier instead of ...g6.",
         notes={8: "Wastes a move. It leaves e5 and f7 weak.", 9: "Breaks the pin and offers the queen.",
                10: "Takes the queen and walks into mate.", 11: "The king has only one square.",
                13: "Checkmate with three minor pieces: the knights and the bishop cover every square."}),
    dict(id="scholars-mate", name="Scholar's Mate", opening="Bishop's Opening", side="white", bait=6,
         line="e4 e5 Bc4 Nc6 Qh5 Nf6 Qxf7#", worst=-24, safe=["g6", "Qe7", "Qf6"],
         about="Queen and bishop both aim at f7, which only the king protects. It works against beginners only; learn it mainly so that it "
               "never happens to you.",
         avoid="After Qh5 protect f7 and e5 together. ...g6 kicks the queen, and after Qf3 you continue ...Nf6 with an easy game.",
         notes={5: "Attacks f7 and also e5.", 6: "Attacks the queen but overlooks the threat on f7.",
                7: "Checkmate: the bishop on c4 protects the queen."}),
    dict(id="fools-mate", name="Fool's Mate", opening="Barnes Opening", side="black", bait=3, line="f3 e5 g4 Qh4#", worst=62,
         safe=["e4", "Nc3", "e3"],
         about="The fastest checkmate in chess. White opens the diagonal from h4 to the king and leaves nothing to block it.",
         avoid="Leave the f- and g-pawns alone in the opening. The diagonal e1-h4 (or e8-h5 for Black) is the most sensitive line on the board.",
         notes={1: "Weakens the diagonal to the king and takes the best square from the knight.",
                3: "Now nothing can block the diagonal.", 4: "Checkmate on move two."}),
    dict(id="blackburne-shilling", name="Blackburne Shilling Gambit", opening="Italian Game", side="black", bait=9,
         line="e4 e5 Nf3 Nc6 Bc4 Nd4 Nxe5 Qg5 Nxf7 Qxg2 Rf1 Qxe4+ Be2 Nf3#", worst=-127, safe=["O-O", "Bxf7+"],
         about="Black leaves the e5 pawn as bait. After White takes it, the queen hits the knight on e5 and the pawn on g2 together, and a "
               "greedy Nxf7 ends in a smothered mate.",
         avoid="Best is not to take the pawn at all: 4. Nxd4 exd4 leaves White better. If you did take on e5, castle after ...Qg5 "
               "instead of grabbing f7.",
         notes={6: "Offers the pawn on e5. Objectively a poor move: 4. Nxd4 gives White the better game.",
                7: "Already the wrong way: the pawn was bait.", 8: "Attacks the knight on e5 and the pawn on g2.",
                9: "Forks queen and rook, but Black's attack is faster.", 10: "Attacks the rook, and e4 is next.",
                13: "Blocks the check, and the bishop now takes the last square from the king.", 14: "Smothered mate: the bishop on e2 is pinned."}),
    dict(id="englund", name="Englund Gambit Trap", opening="Englund Gambit", side="black", bait=11,
         line="d4 e5 dxe5 Nc6 Nf3 Qe7 Bf4 Qb4+ Bd2 Qxb2 Bc3 Bb4 Qd2 Bxc3 Qxc3 Qc1#", worst=-264, safe=["Nc3"],
         about="Black gives a pawn and uses the check on b4 to win b2. If White attacks the queen with Bc3, the bishop gets pinned and the back "
               "rank collapses.",
         avoid="After ...Qxb2 play 6. Nc3, not 6. Bc3. White is then far ahead in development and much better.",
         notes={2: "Offers a pawn. Objectively bad, so this is for quick games only.", 8: "Hits the king, the bishop on f4 and the pawn on b2.",
                11: "Seems to win time against the queen, but the bishop walks into a pin.", 12: "Pins the bishop on c3.",
                15: "Now the back rank is empty.", 16: "Checkmate on the back rank."}),
    dict(id="elephant", name="Elephant Trap", opening="Queen's Gambit Declined", side="black", bait=11,
         line="d4 d5 c4 e6 Nc3 Nf6 Bg5 Nbd7 cxd5 exd5 Nxd5 Nxd5 Bxd8 Bb4+ Qd2 Bxd2+ Kxd2 Kxd8", worst=-38, safe=["e3", "Nf3", "Qc2"],
         about="The knight on f6 looks pinned to the queen, so d5 seems to hang. But the knight can take back anyway, because Black regains the queen "
               "with a bishop check.",
         avoid="Leave the d5 pawn alone and develop with e3. A pin against the queen is only as good as the checks behind it.",
         notes={8: "Protects the knight, and quietly sets the trap.", 11: "Trusts the pin and takes the pawn.",
                12: "Takes anyway and gives up the queen.", 14: "The point: White can only block with the queen.",
                18: "Black has won a knight for a pawn. This trap costs nothing: Black's moves are all normal ones."}),
    dict(id="noahs-ark", name="Noah's Ark Trap", opening="Ruy Lopez", side="black", bait=15,
         line="e4 e5 Nf3 Nc6 Bb5 a6 Ba4 d6 d4 b5 Bb3 Nxd4 Nxd4 exd4 Qxd4 c5 Qd5 Be6 Qc6+ Bd7 Qd5 c4", worst=-50,
         safe=["c3", "a4", "Bd5"],
         about="Black's queenside pawns lock in the bishop on b3. Each pawn move gains time against the queen until ...c4 traps the bishop.",
         avoid="Do not take back on d4 with the queen. Play c3 and give a pawn for development, or put the bishop on d5 first.",
         notes={15: "Takes back, and puts the queen where ...c5 hits it.", 16: "Attacks the queen, and prepares ...c4.",
                18: "Parries the mate threat on f7 and attacks the queen again.", 22: "The bishop on b3 has no square left."}),
    dict(id="lasker", name="Lasker Trap", opening="Albin Countergambit", side="black", bait=11,
         line="d4 d5 c4 e5 dxe5 d4 e3 Bb4+ Bd2 dxe3 Bxb4 exf2+ Ke2 fxg1=N+ Rxg1 Bg4+", worst=-92, safe=["fxe3"],
         about="Famous for promoting to a knight on move seven. If White takes the bishop, the e3 pawn runs through, and the new knight gives "
               "check so that White has no time to save the queen.",
         avoid="Take the pawn with 6. fxe3. It looks ugly, but the game is about equal. Even better, play 4. Nf3 instead of 4. e3.",
         notes={6: "A wedge in White's position: the pawn on d4 is hard to remove.", 11: "Wins the bishop and loses the game.",
                12: "The king cannot take: then the queen on d1 falls to ...Qxd1.",
                14: "Promotes to a knight with check. A queen would allow Qxd8+.", 16: "The skewer wins the queen on d1."}),
    dict(id="fishing-pole", name="Fishing Pole Trap", opening="Ruy Lopez, Berlin Defence", side="black", bait=11,
         line="e4 e5 Nf3 Nc6 Bb5 Nf6 O-O Ng4 h3 h5 hxg4 hxg4 Ne1 Qh4 f3 g3", worst=-209, safe=["c3", "d4", "d3", "Ba4"],
         about="Black dangles a knight on g4 like a bait. If White takes it, the h-file opens for the rook, and the queen joins with mate on h1.",
         avoid="Ignore the knight and play in the centre with d4 or c3. It is not a threat, and White is much better.",
         notes={8: "Offers the knight. Objectively doubtful, but dangerous in quick games.", 10: "Protects the knight and invites hxg4.",
                11: "Opens the h-file against your own king.", 14: "Threatens mate on h1.",
                16: "Closes the escape square f2. Mate on h1 cannot be stopped."}),
    dict(id="budapest-mate", name="Kieninger Trap", opening="Budapest Gambit", side="black", bait=15,
         line="d4 Nf6 c4 e5 dxe5 Ng4 Bf4 Nc6 Nf3 Bb4+ Nbd2 Qe7 a3 Ngxe5 axb4 Nd3#", worst=-61, safe=["Nxe5", "Bxe5", "e3"],
         about="Black ignores the attack on the bishop. If White takes it, the knight mates on d3, because the e-pawn is pinned by the queen.",
         avoid="Before taking on b4, trade a knight on e5. A queen on e7 facing your king on e1 is the warning sign.",
         notes={12: "Lines up with the king on e1. That is the hidden point.", 14: "Takes the pawn back and leaves the bishop hanging.",
                15: "Takes the bishop and allows mate.", 16: "Smothered mate: the pawn on e2 is pinned and cannot take."}),
    dict(id="caro-smothered", name="Caro-Kann Smothered Mate", opening="Caro-Kann Defence, Karpov Variation", side="white", bait=10,
         line="e4 c6 d4 d5 Nc3 dxe4 Nxe4 Nd7 Qe2 Ngf6 Nd6#", worst=14, safe=["Ndf6", "Qc7", "e6"],
         about="White puts the queen on e2 behind the knight. If Black plays the automatic ...Ngf6, the knight mates on d6, because the e7 pawn is pinned.",
         avoid="When Qe2 appears, play ...Ndf6 or ...e6 and give the king air before developing the other knight.",
         notes={9: "An odd-looking move with one idea: it pins the e7 pawn as soon as the knight leaves e4.",
                10: "The normal move in this variation, and here it is mate.", 11: "Smothered mate: the e7 pawn is pinned and cannot take."}),
    dict(id="siberian", name="Siberian Trap", opening="Sicilian Defence, Smith-Morra Gambit", side="black", bait=17,
         line="e4 c5 d4 cxd4 c3 dxc3 Nxc3 Nc6 Nf3 e6 Bc4 Qc7 O-O Nf6 Qe2 Ng4 h3 Nd4 Nxd4 Qh2#", worst=-51,
         safe=["Rd1", "Nb5"],
         about="Queen on c7 and knight on g4 both look at h2, and only the knight on f3 protects it. When White kicks with h3, ...Nd4 removes that defender.",
         avoid="Do not answer ...Ng4 with h3. Rd1 covers d4 and keeps the position level.",
         notes={16: "Aims at h2 together with the queen.", 17: "The automatic kick, and the mistake.",
                18: "Attacks the queen and the knight that guards h2.", 20: "Mate. Taking the knight on g4 instead would have cost the queen."}),
    dict(id="stafford", name="Stafford Gambit Trap", opening="Petrov's Defence, Stafford Gambit", side="black", bait=11,
         line="e4 e5 Nf3 Nf6 Nxe5 Nc6 Nxc6 dxc6 d3 Bc5 Bg5 Nxe4 Bxd8 Bxf2+ Ke2 Bg4#", worst=-217, safe=["Be2", "h3", "Qf3"],
         about="Black gives a pawn for open lines and fast pieces aimed at f2. The pin with Bg5 looks strong, but Black gives up the queen and mates.",
         avoid="Play 6. Be2 calmly and White stays a clean pawn up with a big advantage.",
         notes={6: "Gives up the pawn for good. Objectively bad, but very tricky.", 11: "Pins the knight to the queen, or so it seems.",
                12: "Ignores the pin.", 13: "Takes the queen and gets mated.", 16: "Checkmate with two bishops and a knight."}),
    dict(id="petrov-queen", name="Petrov Queen Trap", opening="Petrov's Defence", side="white", bait=8,
         line="e4 e5 Nf3 Nf6 Nxe5 Nxe4 Qe2 Nf6 Nc6+ Be7 Nxd8", worst=25, safe=["Qe7"],
         about="Black copies White's moves once too often. When the knight on e4 retreats, the knight on e5 moves with a discovered check and wins the queen.",
         avoid="Play 3...d6 before taking on e4. If the queen is already on e2, answer ...Qe7.",
         notes={6: "Takes too early. First ...d6 is right.", 7: "Attacks the knight, and looks through it at the king.",
                8: "Saves the knight and loses the queen.", 9: "Discovered check from the queen, and the knight attacks d8.",
                11: "Wins the queen."}),
    dict(id="magnus-smith", name="Magnus Smith Trap", opening="Sicilian Defence, Sozin Variation", side="white", bait=16,
         line="e4 c5 Nf3 d6 d4 cxd4 Nxd4 Nf6 Nc3 Nc6 Bc4 g6 Nxc6 bxc6 e5 dxe5 Bxf7+ Kxf7 Qxd8", worst=35, safe=["Ng4", "Nd7"],
         about="Black mixes up the Dragon with another set-up. The push e5 opens the d-file, and a bishop sacrifice on f7 pulls the king away from the queen. "
               "It is the same idea as the ICBM Gambit.",
         avoid="Do not take on e5; play ...Ng4. Or choose ...e6 instead of ...g6 against the bishop on c4.",
         notes={12: "Inaccurate in this move order.", 15: "Attacks the knight and offers a pawn to open the d-file.",
                16: "Opens the file between the queens.", 17: "Drags the king away from the queen.", 19: "Wins the queen for a bishop."}),
    dict(id="damiano", name="Damiano Punishment", opening="Damiano Defence", side="white", bait=6,
         line="e4 e5 Nf3 f6 Nxe5 fxe5 Qh5+ Ke7 Qxe5+ Kf7 Bc4+", worst=19, safe=["Qe7"],
         about="Protecting e5 with ...f6 weakens the king. White gives a knight, and the queen comes in with checks that also collect the pawns.",
         avoid="Protect e5 with ...Nc6 instead of ...f6. If it has happened, answer 3. Nxe5 with ...Qe7, not ...fxe5.",
         notes={4: "Protects the pawn but opens the diagonal to the king.", 5: "Gives up the knight for a winning attack.",
                6: "Accepts. Now the queen gets to h5 with check.", 11: "The king is driven around the board. White has two pawns and a winning attack."}),
    dict(id="halosar", name="Halosar Trap", opening="Blackmar-Diemer Gambit", side="white", bait=14,
         line="d4 d5 e4 dxe4 Nc3 Nf6 f3 exf3 Qxf3 Qxd4 Be3 Qb4 O-O-O Bg4 Nb5 Bxf3 Nxc7#", worst=-173, safe=["c6", "e5"],
         about="White gives two pawns for development. Black's tempting pin on g4 fails, because White ignores the attacked queen and mates on c7.",
         avoid="After White castles, play ...c6 to cover b5. You are then two pawns up with the better position.",
         notes={11: "Attacks the queen, and gives the second pawn for time.", 14: "Attacks queen and rook together, but misses the mate threat.",
                15: "Ignores the attack on the queen and threatens mate on c7.", 17: "Checkmate: the rook on d1 takes away the d-file."}),
    dict(id="mortimer", name="Mortimer Trap", opening="Ruy Lopez, Berlin Defence", side="black", bait=9,
         line="e4 e5 Nf3 Nc6 Bb5 Nf6 d3 Ne7 Nxe5 c6 Bc4 Qa5+ Nc3 Qxe5", worst=-32, safe=["Nc3", "O-O", "Nbd2"],
         about="Black retreats the knight and leaves e5 hanging. After Nxe5 c6 the bishop is attacked, and a queen check picks up the knight on e5.",
         avoid="Do not take on e5; just develop. If you did take, 6. Nc4 is the trickiest reply, because it threatens mate on d6.",
         notes={8: "Uncovers the e5 pawn on purpose.", 9: "Takes the bait.", 10: "Attacks the bishop, and opens the way to a5 for the queen.",
                12: "Check, with the knight on e5 in sight.", 14: "Wins the knight."}),
    dict(id="from", name="From's Gambit Mate", opening="Bird Opening", side="black", bait=7,
         line="f4 e5 fxe5 d6 exd6 Bxd6 Nc3 Qh4+ g3 Qxg3+ hxg3 Bxg3#", worst=-48, safe=["Nf3"],
         about="The f-pawn's move opened the diagonal to White's king. Black gives a pawn to get bishop and queen onto it quickly.",
         avoid="Play 4. Nf3 at once. It covers h4, and White keeps the extra pawn.",
         notes={6: "Threatens ...Qh4+ with mate.", 7: "Develops the wrong knight: h4 is not covered.",
                8: "The weak diagonal decides.", 10: "Sacrifices the queen to open the way for the bishop.", 12: "Checkmate."}),
    dict(id="qga-corner", name="Queen's Gambit Accepted Rook Trap", opening="Queen's Gambit Accepted", side="white", bait=10,
         line="d4 d5 c4 dxc4 e3 b5 a4 c6 axb5 cxb5 Qf3", worst=22, safe=["Bb7", "Nf6", "e6"],
         about="Black tries to keep the extra pawn on c4. White breaks up the pawns, and the queen appears on f3, where it attacks the rook in the corner.",
         avoid="Do not hold on to the pawn with ...b5. Give it back and develop with ...Nf6 and ...e6.",
         notes={6: "Greedy: the diagonal to a8 becomes a problem.", 7: "Attacks the pawn chain.",
                10: "Takes back and opens the diagonal from f3 to a8.", 11: "Attacks the rook. Black must give up a piece to save it."}),
]
BY_ID = {t["id"]: t for t in TRAPS}
SCAN = max(len(t["line"].split()) for t in TRAPS) + 4


@lru_cache(maxsize=None)
def _moves(tid, order=0):
    """The moves of one move order, and the position keys before each move."""
    trap, board, out, keys = BY_ID[tid], chess.Board(), [], []
    line, notes = trap["line"].split(), trap["notes"]
    if order:
        _, start, own = trap["orders"][order - 1]
        start = start.split()
        line, notes = start + line[len(start):], {**{p: x for p, x in notes.items() if p > len(start)}, **own}
    for ply, san in enumerate(line, 1):
        move = board.parse_san(san)
        keys.append(board.epd())
        idea = notes.get(ply) or move_idea(board, move)
        board.push(move)
        out.append({"uci": move.uci(), "san": san, "fen": board.fen(), "name": "The mistake" if ply == trap["bait"] else None, "idea": idea})
    return out, keys


def _branches(trap, keys):
    """The opponent's other moves that can occur in the move order with these positions."""
    out = []
    for moves, answer, text in trap.get("branches", ()):
        *before, other = moves.split()
        board = chess.Board()
        for san in before:
            board.push_san(san)
        if board.epd() in keys:
            fen = board.fen()
            board.push_san(other)
            out.append({"at": len(before), "fen": fen, "san": other, "fen_after": board.fen(), "answer": answer, "text": text})
    return out


def risk(trap):
    """What the trap costs when the opponent answers well, in words."""
    cp, side = trap["worst"], trap["side"].capitalize()
    if cp > 40:
        return f"Safe to try: {side} is fine even if the opponent sees it."
    if cp > -65:
        return "Safe to try: the game is about equal if the opponent sees it."
    if cp > -140:
        return f"Some risk: {side} is worse, by about a pawn, if the opponent plays well."
    return f"Risky: {side} is clearly worse if the opponent plays well. Better for quick games than for serious ones."


@lru_cache(maxsize=4096)
def _positions(pgn):
    """{position before a move: (ply, san)} for the first moves of a stored game."""
    if re.search(r'^\[(FEN|SetUp) "(?!0")', pgn, re.M):
        return {}
    text = re.sub(r"\{[^}]*\}|;[^\n]*", " ", re.sub(r"^\[.*\]\s*$", "", pgn, flags=re.M))
    while (flat := re.sub(r"\([^()]*\)", " ", text)) != text:
        text = flat
    board, out = chess.Board(), {}
    for token in re.sub(r"\d+\.+|\$\d+|[!?]+", " ", text).split():
        if len(out) >= SCAN:
            break
        try:
            move = board.parse_san(token)
        except ValueError:
            break
        out[board.epd()] = (len(out) + 1, board.san(move))
        board.push(move)
    return out


def in_games(db):
    """{trap id: [{game_id, ply, what}]}: positions of the user's games one move before the bait."""
    keys = {}
    for t in TRAPS:
        keys.setdefault(_moves(t["id"])[1][t["bait"] - 1], []).append(t)
    found = {t["id"]: [] for t in TRAPS}
    for g in db.all("SELECT id, pgn, user_color FROM games WHERE user_color IS NOT NULL ORDER BY played_at DESC, id DESC"):
        pos = _positions(g["pgn"])
        for key in keys.keys() & pos.keys():
            for t in keys[key]:
                ply, san = pos[key]
                moves = _moves(t["id"])
                took = san == moves[0][t["bait"] - 1]["san"]
                if g["user_color"] != t["side"]:
                    what = "fell" if took else "avoided"
                elif not took:
                    what = "declined"
                else:
                    after = pos.get(moves[1][t["bait"]])
                    what = "sprung" if after and after[1] == moves[0][t["bait"]]["san"] else "missed"
                found[t["id"]].append({"game_id": g["id"], "ply": ply + (what == "missed"), "what": what})
    return found


def from_position(epd):
    """Traps whose line, in any move order, passes through this position before the losing move."""
    out = []
    for t in TRAPS:
        for i in range(1 + len(t.get("orders", ()))):
            moves, keys = _moves(t["id"], i)
            if epd in keys[:t["bait"]]:
                at = keys.index(epd)
                out.append({"id": t["id"], "name": t["name"], "side": t["side"], "next": moves[at]["san"],
                            "bait_next": at == t["bait"] - 1})
                break
    return out


def _alt(trap):
    """The other move order up to the losing move, if there is one."""
    return [m["san"] for m in _moves(trap["id"], 1)[0][:trap["bait"]]] if trap.get("orders") else None


def listing(db):
    games = in_games(db)
    return [{"id": t["id"], "name": t["name"], "alias": t.get("alias"), "opening": t["opening"], "side": t["side"],
             "san": t["line"].split()[:t["bait"]],
             "alt": _alt(t), "first": [t["line"].split()[0], *(o[1].split()[0] for o in t.get("orders", ()))], "risk": risk(t).split(":")[0].split(".")[0], "games": games[t["id"]]} for t in TRAPS]


def detail(db, tid):
    t = BY_ID.get(tid)
    if t is None:
        return None
    orders = []
    for i, name in enumerate([t.get("order", "Main line"), *(o[0] for o in t.get("orders", ()))]):
        moves, keys = _moves(tid, i)
        orders.append({"name": name, "moves": moves, "branches": _branches(t, keys)})
    return {"id": t["id"], "name": t["name"], "alias": t.get("alias"), "eco": t["opening"], "color": t["side"],
            "moves": orders[0]["moves"], "start_fen": chess.STARTING_FEN, "continuations": [], "about": t["about"],
            "trap": {"bait": t["bait"], "safe": t["safe"], "avoid": t["avoid"], "risk": risk(t), "orders": orders, "games": in_games(db)[tid]}}
