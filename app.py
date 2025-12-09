# app.py
from flask import Flask, render_template_string, request, jsonify
import numpy as np
import copy
import random
import time

app = Flask(__name__)

# ----- 設定 -----
INITIAL_SECONDS = 10 * 60  # 10分 = 600秒

# ----- ゲームロジック -----
DIRECTIONS = [
    (-1, -1), (-1, 0), (-1, 1),
    (0, -1),          (0, 1),
    (1, -1),  (1, 0), (1, 1)
]

def init_board():
    b = np.zeros((8,8), dtype=int)
    b[3,3] = 2; b[3,4] = 1; b[4,3] = 1; b[4,4] = 2
    return b

def board_to_list(board):
    return board.tolist()

def valid_moves(board, player):
    moves = []
    opponent = 2 if player == 1 else 1
    for r in range(8):
        for c in range(8):
            if board[r][c] != 0: continue
            legal = False
            for dr, dc in DIRECTIONS:
                rr, cc = r+dr, c+dc
                found_op = False
                while 0 <= rr < 8 and 0 <= cc < 8:
                    if board[rr][cc] == opponent:
                        found_op = True
                    elif board[rr][cc] == player and found_op:
                        legal = True; break
                    else:
                        break
                    rr += dr; cc += dc
                if legal:
                    moves.append((r,c)); break
    return moves

def apply_move(board, row, col, player):
    opponent = 2 if player == 1 else 1
    nb = copy.deepcopy(board)
    nb[row][col] = player
    for dr, dc in DIRECTIONS:
        r, c = row+dr, col+dc
        flip = []
        while 0 <= r < 8 and 0 <= c < 8 and nb[r][c] == opponent:
            flip.append((r,c))
            r += dr; c += dc
        if 0 <= r < 8 and 0 <= c < 8 and nb[r][c] == player:
            for rr, cc in flip:
                nb[rr][cc] = player
    return nb

#aiの思考
def ai_select_move(board, player):
    moves = valid_moves(board, player)
    if not moves: return None
    best_moves=[]; best_gain=-10**9
    for (r,c) in moves:
        nb = apply_move(board, r, c, player)
        gain = int((nb == player).sum() - (board == player).sum())
        if gain > best_gain:
            best_gain = gain; best_moves=[(r,c)]
        elif gain == best_gain:
            best_moves.append((r,c))
    return random.choice(best_moves)

def game_over(board):
    return len(valid_moves(board,1))==0 and len(valid_moves(board,2))==0

def score(board):
    return int((board==1).sum()), int((board==2).sum())

# ----- ゲーム状態（サーバ側） -----
game_state = {
    "board": init_board(),
    "current": None,        # 1 or 2 (whoseターン)
    "mode": None,           # 'hva' or 'hvh'
    "human_color": None,    # when mode == 'hva', human_color is 1 or 2
    "time_left": {1: INITIAL_SECONDS, 2: INITIAL_SECONDS},
    "turn_start": None,     # time.time() when current player's turn started
    "winner": None,         # 1/2 for winner, 'timeout' if ended by time, 'draw' if tie, None otherwise
    "winner_player": None,  # numeric winner for timeout or normal end (None for draw)
}

# ----- HTML (レスポンシブ対応、モード選択、時計表示) -----
INDEX_HTML = """
<!doctype html>
<html>
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Othello — Web</title>
<style>
  :root{
    --gap:4px;
  }
  body{font-family:system-ui,Segoe UI,Roboto,Arial;margin:12px;background:#fafafa;color:#111}
  h2{margin-top:0}
  #controls{margin-bottom:10px;display:flex;flex-wrap:wrap;gap:8px}
  button{padding:8px 12px;border-radius:8px;border:0;background:#0288d1;color:white;cursor:pointer}
  #board{display:grid;grid-template-columns:repeat(8,1fr);gap:var(--gap);max-width:min(480px,90vmin);margin-bottom:12px;}
  .cell{aspect-ratio:1/1;background:#2e7d32;border-radius:6px;display:flex;align-items:center;justify-content:center;cursor:pointer;box-shadow:rgba(0,0,0,0.15) 0 1px 2px}
  .cell.empty{background:#4caf50}
  .stone{width:80%;height:80%;border-radius:50%;display:flex;align-items:center;justify-content:center}
  .stone.x{background:#111}
  .stone.o{background:#fafafa}
  #info{margin-bottom:8px;display:flex;align-items:center;gap:12px;flex-wrap:wrap}
  #status{font-weight:600}
  #clocks{display:flex;gap:8px;align-items:center}
  .clock{padding:6px 8px;border-radius:8px;background:white;box-shadow:rgba(0,0,0,0.06) 0 1px 2px}
  #moves{font-size:14px;color:#333;word-break:break-word}
  @media (max-width:420px){
    body{margin:8px}
    button{padding:8px 10px;font-size:14px}
  }
</style>
</head>
<body>
  <h2>Othello</h2>
  <div id="controls">
    <button onclick="startGame('hva',1,1)">Human vs AI — You play Black (先攻)</button>
    <button onclick="startGame('hva',2,1)">Human vs AI — You play White (後攻)</button>
    <button onclick="startGame('hvh',null,1)">Human vs Human (同端末)</button>
    <button id="restart" style="background:#e53935">Restart</button>
  </div>

  <div id="info">
    <div id="status">Choose mode to start</div>
    <div id="clocks">
      <div class="clock">Black (1): <span id="clock1">--:--</span></div>
      <div class="clock">White (2): <span id="clock2">--:--</span></div>
    </div>
  </div>

  <div id="board" role="grid" aria-label="Othello board"></div>
  <div id="moves"></div>

<script>
let boardElem = document.getElementById('board');
let statusEl = document.getElementById('status');
let movesDiv = document.getElementById('moves');
let clock1 = document.getElementById('clock1');
let clock2 = document.getElementById('clock2');
let pollInterval = null;
let lastState = null;

function secToStr(s){
  if(s < 0) s = 0;
  const m = Math.floor(s/60);
  const sec = Math.floor(s%60);
  return String(m).padStart(2,'0') + ':' + String(sec).padStart(2,'0');
}

async function fetchState(){
  const res = await fetch('/state');
  return res.json();
}

function renderBoard(b){
  boardElem.innerHTML = '';
  for(let r=0;r<8;r++){
    for(let c=0;c<8;c++){
      const v = b[r][c];
      const cell = document.createElement('div');
      cell.className = 'cell ' + (v===0 ? 'empty' : '');
      cell.dataset.r = r; cell.dataset.c = c;
      if(v===1){
        const s = document.createElement('div'); s.className='stone x'; s.textContent='';
        cell.appendChild(s);
      } else if(v===2){
        const s = document.createElement('div'); s.className='stone o'; s.textContent='';
        cell.appendChild(s);
      }
      boardElem.appendChild(cell);
      cell.addEventListener('click', onClickCell);
    }
  }
}

function showMoves(list){
  movesDiv.textContent = 'Legal moves for current player: ' + JSON.stringify(list);
}

async function onClickCell(e){
  const r = parseInt(this.dataset.r), c = parseInt(this.dataset.c);
  try{
    const res = await fetch('/move', {
      method:'POST',
      headers:{'Content-Type':'application/json'},
      body: JSON.stringify({r,c})
    });
    const js = await res.json();
    if(!res.ok){
      alert(js.error || 'Illegal');
      // also refresh UI
      const s = await fetchState();
      applyStateToUI(s);
      return;
    }
    applyStateToUI(js);
    // if after move it's AI turn, ask server to perform AI move
    if(js.current && js.mode === 'hva' && js.current !== js.human_color){
      await fetch('/ai_move', {method:'POST'});
      const s2 = await fetchState();
      applyStateToUI(s2);
    }
  }catch(err){
    console.error(err);
  }
}

async function startGame(mode, human_color, start_player){
  await fetch('/start', {
    method:'POST',
    headers:{'Content-Type':'application/json'},
    body: JSON.stringify({mode, human_color, start_player})
  });
  // start polling state
  if(pollInterval) clearInterval(pollInterval);
  pollInterval = setInterval(async ()=>{
    const s = await fetchState();
    applyStateToUI(s);
    // if it's AI turn in Human vs AI, trigger AI move
    if(s.current && s.mode === 'hva' && s.current !== s.human_color && !s.winner){
      // call ai_move
      await fetch('/ai_move', {method:'POST'});
      const s2 = await fetchState();
      applyStateToUI(s2);
    }
  }, 1000);

  const s = await fetchState();
  applyStateToUI(s);
}

document.getElementById('restart').addEventListener('click', async ()=>{
  if(pollInterval) { clearInterval(pollInterval); pollInterval=null; }
  await fetch('/restart', {method:'POST'});
  boardElem.innerHTML = '';
  movesDiv.textContent = '';
  statusEl.textContent = 'Choose mode to start';
  clock1.textContent = '--:--';
  clock2.textContent = '--:--';
});

function applyStateToUI(s){
  lastState = s;
  renderBoard(s.board);
  // status message
  if(s.winner){
    if(s.winner === 'timeout'){
      statusEl.textContent = 'Time out — Winner: ' + (s.winner_player === 1 ? 'Black(1)' : 'White(2)');
      alert('Time out — Winner: ' + (s.winner_player === 1 ? 'Black(1)' : 'White(2)') + '\\nFinal score - Black: '+s.score[0]+' White: '+s.score[1]);
    } else if(s.winner === 'draw'){
      statusEl.textContent = 'Game over — Draw';
      alert('Game over — Draw' + '\\nFinal score - Black: '+s.score[0]+' White: '+s.score[1]);
    } else {
      // numeric winner (1 or 2)
      statusEl.textContent = 'Game over — Winner: ' + (s.winner === 1 ? 'Black(1)' : 'White(2)');
      alert('Game over — Winner: ' + (s.winner === 1 ? 'Black(1)' : 'White(2)') + '\\nFinal score - Black: '+s.score[0]+' White: '+s.score[1]);
    }
    // stop polling
    if(pollInterval){ clearInterval(pollInterval); pollInterval=null; }
    return;
  }

  if(s.current === null){
    statusEl.textContent = 'Game over — no moves';
  } else {
    if(s.mode === 'hva'){
      if(s.current === s.human_color){
        // your turn
        const sym = s.human_color === 1 ? 'Black (X)' : 'White (O)';
        statusEl.textContent = 'Your turn — you are ' + sym;
      } else {
        statusEl.textContent = 'AI thinking...';
      }
    } else {
      statusEl.textContent = 'Turn: ' + (s.current === 1 ? 'Black (1)' : 'White (2)');
    }
  }

  // clocks
  clock1.textContent = secToStr(s.time_left[1]);
  clock2.textContent = secToStr(s.time_left[2]);

  // legal moves (for the current player)
  showMoves(s.legal || []);
}

</script>
</body>
</html>
"""

# ----- ユーティリティ（サーバ側の時間管理） -----
def deduct_time_for_current():
    """呼ばれる直前の current の経過時間を差し引く（呼び出し時点の now を使用）"""
    now = time.time()
    cur = game_state['current']
    if cur not in [1,2] or game_state['turn_start'] is None:
        game_state['turn_start'] = now
        return
    elapsed = now - game_state['turn_start']
    # 減算
    game_state['time_left'][cur] = max(0.0, game_state['time_left'][cur] - elapsed)
    # 更新 turn_start
    game_state['turn_start'] = now
    # タイムアウト判定
    if game_state['time_left'][cur] <= 0:
        # 対戦終了、相手の勝ち
        winner = 1 if cur == 2 else 2
        game_state['winner'] = 'timeout'
        game_state['winner_player'] = winner
        # clear current to indicate ended
        game_state['current'] = None

def ensure_time_on_state_request():
    """/state 呼び出しごとに現在ターンの経過時間を差し引く（ただしターン中の短い差分）"""
    now = time.time()
    cur = game_state['current']
    if cur in [1,2] and game_state['turn_start'] is not None:
        elapsed = now - game_state['turn_start']
        tl = {
            1: max(0.0, game_state['time_left'][1] - (elapsed if cur==1 else 0)),
            2: max(0.0, game_state['time_left'][2] - (elapsed if cur==2 else 0))
        }
    else:
        tl = {
            1: game_state['time_left'][1],
            2: game_state['time_left'][2]
        }
    # タイムアウト判定（厳密には move/post で処理されるがここでも簡易判定）
    for p in [1,2]:
        if tl[p] <= 0 and game_state.get('winner') is None:
            game_state['winner'] = 'timeout'
            game_state['winner_player'] = 1 if p == 2 else 2
            game_state['current'] = None
    return tl

# ----- API: 現在の状態 -----
@app.route('/state')
def state():
    b = game_state['board']
    cur = game_state['current']
    mode = game_state['mode']
    human_color = game_state['human_color']
    # 現在のターンの経過時間を考慮して一時的に返す
    tl = ensure_time_on_state_request()
    legal = []
    if cur in [1,2]:
        legal = valid_moves(b, cur)
    msg = ""
    if game_state['winner']:
        msg = "Game ended"
    else:
        if mode == 'hva':
            if cur == human_color:
                msg = "Your turn"
            elif cur in [1,2]:
                msg = "AI thinking..."
            else:
                msg = "Choose mode"
        elif mode == 'hvh':
            if cur == 1:
                msg = "Black to move"
            elif cur == 2:
                msg = "White to move"
            else:
                msg = "Choose mode"
        else:
            msg = "Choose mode"
    return jsonify(board=board_to_list(b),
                   current=cur,
                   mode=mode,
                   human_color=human_color,
                   legal=legal,
                   msg=msg,
                   time_left={1: int(tl[1]), 2: int(tl[2])},
                   winner=game_state.get('winner'),
                   winner_player=game_state.get('winner_player'),
                   score=score(b))

# ----- API: ゲーム開始 -----
@app.route('/start', methods=['POST'])
def start():
    payload = request.get_json() or {}
    mode = payload.get('mode', 'hva')
    human_color = payload.get('human_color')  # may be None in hvh
    start_player = int(payload.get('start_player', 1))

    # 初期化
    game_state['board'] = init_board()
    game_state['mode'] = mode
    game_state['human_color'] = int(human_color) if human_color in [1,2] else None
    game_state['current'] = int(start_player)
    game_state['time_left'] = {1: INITIAL_SECONDS, 2: INITIAL_SECONDS}
    game_state['turn_start'] = time.time()
    game_state['winner'] = None
    game_state['winner_player'] = None

    # もし Human vs AI で AI が先手ならAIに1手打たせる
    if mode == 'hva':
        # human_color must be set (client sets it)
        if game_state['human_color'] not in [1,2]:
            return jsonify(error="human_color required for Human vs AI"), 400
        # if start player is AI (i.e. start_player != human_color), execute AI move now
        if game_state['current'] != game_state['human_color']:
            # AI makes move as current player
            now = time.time()
            elapsed = now - game_state['turn_start']
            game_state['time_left'][game_state['current']] = max(0.0, game_state['time_left'][game_state['current']] - elapsed)
            mv = ai_select_move(game_state['board'], game_state['current'])
            if mv:
                game_state['board'] = apply_move(game_state['board'], mv[0], mv[1], game_state['current'])
            # decide next player robustly
            other = 1 if game_state['human_color']==2 else 2
            if len(valid_moves(game_state['board'], game_state['human_color']))>0:
                game_state['current'] = game_state['human_color']
            elif len(valid_moves(game_state['board'], other))>0:
                game_state['current'] = other
            else:
                # both can't move => game end; determine winner by score
                sc = score(game_state['board'])
                if sc[0] > sc[1]:
                    game_state['winner'] = 1; game_state['winner_player'] = 1
                elif sc[1] > sc[0]:
                    game_state['winner'] = 2; game_state['winner_player'] = 2
                else:
                    game_state['winner'] = 'draw'; game_state['winner_player'] = None
                game_state['current'] = None
            game_state['turn_start'] = time.time()
    return jsonify(ok=True)

# ----- API: 人間の手（および人間対人間用） -----
@app.route('/move', methods=['POST'])
def move():
    if game_state.get('winner'):
        return jsonify(error="Game already ended."), 400
    payload = request.get_json() or {}
    try:
        r = int(payload.get('r')); c = int(payload.get('c'))
    except:
        return jsonify(error="Invalid coordinates"), 400

    b = game_state['board']; cur = game_state['current']
    mode = game_state['mode']

    if cur not in [1,2]:
        return jsonify(error="Not currently playing."), 400

    # 時間差し引き（現在のプレイヤーに対して）
    deduct_time_for_current()
    if game_state.get('winner'):
        return jsonify(error="Time out occurred."), 400

    # Who is allowed to make a move from the client?
    if mode == 'hva':
        # only human may send /move; human_color indicates which player the client controls
        human_color = game_state['human_color']
        if cur != human_color:
            return jsonify(error="It's not your turn."), 400
    elif mode == 'hvh':
        # both players are allowed on same client, allow either as long as it's current
        pass
    else:
        return jsonify(error="Game mode not set."), 400

    legal = valid_moves(b, cur)
    if (r,c) not in legal:
        return jsonify(error="Illegal move.", board=board_to_list(b), legal=legal), 400

    # apply human move
    b = apply_move(b, r, c, cur)
    game_state['board'] = b

    # 次のターン決定（正しいパス処理を行う）
    other = 1 if cur==2 else 2
    moves_other = valid_moves(game_state['board'], other)
    moves_cur = valid_moves(game_state['board'], cur)

    if moves_other:
        next_player = other
    elif moves_cur:
        # opponent cannot move, current continues (pass)
        next_player = cur
    else:
        # 両者とも動けない -> 終了
        next_player = None

    game_state['current'] = next_player
    game_state['turn_start'] = time.time()

    # スコア・勝敗チェック
    sc = score(game_state['board'])
    if game_state['current'] is None:
        # game end -> decide winner or draw
        if sc[0] > sc[1]:
            game_state['winner'] = 1; game_state['winner_player'] = 1
        elif sc[1] > sc[0]:
            game_state['winner'] = 2; game_state['winner_player'] = 2
        else:
            game_state['winner'] = 'draw'; game_state['winner_player'] = None
        return jsonify(board=board_to_list(game_state['board']), msg="Game over", legal=[], score=sc, game_over=True, winner=game_state['winner'], winner_player=game_state['winner_player'])

    return jsonify(board=board_to_list(game_state['board']), msg="Moved", legal=valid_moves(game_state['board'], game_state['current']), score=sc, game_over=False, current=game_state['current'], mode=game_state['mode'], human_color=game_state['human_color'], time_left={1:int(game_state['time_left'][1]),2:int(game_state['time_left'][2])})

# ----- API: AI に1手打たせる（クライアントが呼び出す） -----
@app.route('/ai_move', methods=['POST'])
def ai_move_endpoint():
    if game_state.get('winner'):
        return jsonify(error="Game already ended."), 400
    cur = game_state['current']
    mode = game_state['mode']
    if mode != 'hva':
        return jsonify(error="AI move only valid in Human vs AI mode."), 400
    human_color = game_state['human_color']
    ai_player = 1 if human_color==2 else 2
    # only allow if it's AI's turn
    if cur != ai_player:
        return jsonify(error="Not AI's turn."), 400

    # 時間差し引き（AI の消費時間）
    deduct_time_for_current()
    if game_state.get('winner'):
        return jsonify(error="Time out occurred."), 400

    mv = ai_select_move(game_state['board'], cur)
    if mv:
        game_state['board'] = apply_move(game_state['board'], mv[0], mv[1], cur)

    # 次のターンは人間（もし人間に合法手がなければAIが続ける）
    other = human_color
    moves_other = valid_moves(game_state['board'], other)
    moves_ai = valid_moves(game_state['board'], ai_player)

    if moves_other:
        game_state['current'] = other
    elif moves_ai:
        game_state['current'] = ai_player
    else:
        game_state['current'] = None
        # game end -> decide winner or draw
        sc = score(game_state['board'])
        if sc[0] > sc[1]:
            game_state['winner'] = 1; game_state['winner_player'] = 1
        elif sc[1] > sc[0]:
            game_state['winner'] = 2; game_state['winner_player'] = 2
        else:
            game_state['winner'] = 'draw'; game_state['winner_player'] = None

    game_state['turn_start'] = time.time()

    sc = score(game_state['board'])
    return jsonify(board=board_to_list(game_state['board']), current=game_state['current'], mode=game_state['mode'], human_color=game_state['human_color'], legal=valid_moves(game_state['board'], game_state['current']) if game_state['current'] else [], score=sc, time_left={1:int(game_state['time_left'][1]),2:int(game_state['time_left'][2])}, winner=game_state.get('winner'), winner_player=game_state.get('winner_player'))

# ----- Restart -----
@app.route('/restart', methods=['POST'])
def restart():
    game_state['board'] = init_board()
    game_state['current'] = None
    game_state['mode'] = None
    game_state['human_color'] = None
    game_state['time_left'] = {1: INITIAL_SECONDS, 2: INITIAL_SECONDS}
    game_state['turn_start'] = None
    game_state['winner'] = None
    game_state['winner_player'] = None
    return jsonify(ok=True)

# ----- index -----
@app.route('/')
def index():
    return render_template_string(INDEX_HTML)

if __name__ == '__main__':
    app.run(debug=True, host='0.0.0.0', threaded=True)
