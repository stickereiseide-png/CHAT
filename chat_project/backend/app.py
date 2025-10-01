import os
from flask import Flask, request, jsonify
from flask_socketio import SocketIO, emit, join_room, leave_room
from flask_cors import CORS
from database import db
from models import Atendente, Cliente, ChatSessao, Mensagem, Faq
import openai
import bcrypt
from dotenv import load_dotenv

load_dotenv()

# --- Configuração Inicial ---
app = Flask(__name__)
basedir = os.path.abspath(os.path.dirname(__file__))
app.config['SECRET_KEY'] = os.getenv('SECRET_KEY', 'um-segredo-muito-forte-e-dificil-de-adivinhar')
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///' + os.path.join(basedir, 'chat.db')
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

CORS(app, resources={r"/*": {"origins": "*"}})
db.init_app(app)
socketio = SocketIO(app, cors_allowed_origins="*", async_mode='eventlet')

openai.api_key = os.getenv("OPENAI_API_KEY")
if not openai.api_key:
    print("AVISO: A variável de ambiente OPENAI_API_KEY não foi definida.")

atendentes_sids = {}

# --- Funções Auxiliares ---
def buscar_resposta_faq(texto_cliente):
    texto_cliente_lower = texto_cliente.lower()
    faqs = Faq.query.all()
    for faq in faqs:
        palavras_chave = [p.strip() for p in faq.palavras_chave.lower().split(',')]
        if any(palavra in texto_cliente_lower for palavra in palavras_chave):
            return faq.resposta
    return None

# --- Rotas HTTP ---
@app.route('/api/login/atendente', methods=['POST'])
def login_atendente():
    data = request.get_json()
    nome = data.get('nome')
    senha_texto_plano = data.get('senha')
    atendente = Atendente.query.filter_by(nome=nome).first()
    
    if atendente and bcrypt.checkpw(senha_texto_plano.encode('utf-8'), atendente.senha.encode('utf-8')):
        return jsonify({'success': True, 'nome': atendente.nome})
    
    return jsonify({'success': False, 'message': 'Credenciais inválidas'}), 401

# --- Eventos do WebSocket ---

@socketio.on('connect')
def handle_connect():
    print(f"Dispositivo conectado: {request.sid}")

@socketio.on('disconnect')
def handle_disconnect():
    sid = request.sid
    atendente_id_desconectado = None
    for id, atendente_sid in atendentes_sids.items():
        if atendente_sid == sid:
            atendente_id_desconectado = id
            break
    
    if atendente_id_desconectado:
        del atendentes_sids[atendente_id_desconectado]
        atendente = Atendente.query.get(atendente_id_desconectado)
        if atendente:
            atendente.status = 'offline'
            db.session.commit()
            print(f"Atendente {atendente.nome} ficou offline.")
            socketio.emit('atendente_status_update', {'nome': atendente.nome, 'status': 'offline'}, broadcast=True)
    print(f"Dispositivo desconectado: {sid}")

@socketio.on('atendente_entrou')
def handle_atendente_entrou(data):
    nome = data.get('nome')
    atendente = Atendente.query.filter_by(nome=nome).first()
    if atendente:
        atendente.status = 'online'
        db.session.commit()
        atendentes_sids[atendente.id] = request.sid
        print(f"Atendente {atendente.nome} online. ID: {atendente.id}, SID: {request.sid}")
        
        clientes_em_espera = ChatSessao.query.filter_by(status='aguardando_atendente').all()
        lista_clientes = [{'sessao_id': s.id, 'cliente_nome': s.cliente.nome} for s in clientes_em_espera]
        emit('lista_espera_atualizada', lista_clientes)

@socketio.on('cliente_entrou')
def handle_cliente_entrou(data):
    nome = data.get('nome')
    sid = request.sid
    
    cliente = Cliente(nome=nome, session_id=sid)
    db.session.add(cliente)
    db.session.commit()
    
    nova_sessao = ChatSessao(cliente_id=cliente.id, status='ativo_ia')
    db.session.add(nova_sessao)
    db.session.commit()
    
    room_name = f"sessao_{nova_sessao.id}"
    join_room(room_name)
    
    mensagem_inicial = 'Olá! Eu sou a assistente virtual. Como posso ajudar?'
    emit('sessao_iniciada_ia', {
        'sessao_id': nova_sessao.id,
        'room': room_name,
        'mensagem_inicial': mensagem_inicial
    })
    
    msg_ia = Mensagem(sessao_id=nova_sessao.id, remetente_tipo='ia', remetente_nome='Assistente Virtual', texto=mensagem_inicial)
    db.session.add(msg_ia)
    db.session.commit()

@socketio.on('enviar_mensagem')
def handle_enviar_mensagem(data):
    sessao_id = data.get('sessao_id')
    texto = data.get('texto')
    remetente_nome = data.get('remetente_nome')
    room = f"sessao_{sessao_id}"
    
    sessao = ChatSessao.query.get(sessao_id)
    if not sessao: return

    socketio.emit('stop_typing', {'remetente_nome': remetente_nome}, to=room)

    remetente_tipo = 'cliente' if remetente_nome == sessao.cliente.nome else 'atendente'
    msg = Mensagem(sessao_id=sessao_id, remetente_tipo=remetente_tipo, remetente_nome=remetente_nome, texto=texto)
    db.session.add(msg)
    db.session.commit()
    
    socketio.emit('nova_mensagem', {
        'id': msg.id,
        'sessao_id': sessao_id,
        'remetente_nome': remetente_nome,
        'texto': texto,
        'lida': msg.lida
    }, to=room)

    if sessao.status == 'ativo_ia':
        if texto.strip().lower() == '/atendente':
            sessao.status = 'aguardando_atendente'
            db.session.commit()
            msg_sistema = "Ok, estou transferindo você para um de nossos atendentes. Por favor, aguarde."
            socketio.emit('nova_mensagem', {'id': -1, 'sessao_id': sessao_id, 'remetente_nome': 'Sistema', 'texto': msg_sistema}, to=room)
            socketio.emit('novo_cliente_na_fila', {'sessao_id': sessao.id, 'cliente_nome': sessao.cliente.nome}, broadcast=True)
        else:
            resposta_final = None
            remetente_resposta = 'Assistente Virtual'
            resposta_faq = buscar_resposta_faq(texto)
            if resposta_faq:
                resposta_final = resposta_faq
                remetente_resposta = 'Assistente Virtual (FAQ)'
            else:
                try:
                    historico_msgs = Mensagem.query.filter_by(sessao_id=sessao_id).order_by(Mensagem.timestamp.asc()).all()
                    mensagens_para_api = [{"role": "system", "content": "Você é um assistente virtual amigável e eficiente."}]
                    for m in historico_msgs:
                        role = "assistant" if m.remetente_tipo in ['ia', 'sistema'] else "user"
                        mensagens_para_api.append({"role": role, "content": m.texto})
                    response = openai.chat.completions.create(model="gpt-3.5-turbo", messages=mensagens_para_api, temperature=0.7)
                    resposta_final = response.choices[0].message.content
                    remetente_resposta = 'Assistente Virtual (GPT)'
                except Exception as e:
                    print(f"Erro ao chamar a API da OpenAI: {e}")
                    resposta_final = "Desculpe, estou com um problema técnico no momento e não consigo responder."
            
            if resposta_final:
                msg_ia = Mensagem(sessao_id=sessao_id, remetente_tipo='ia', remetente_nome=remetente_resposta, texto=resposta_final)
                db.session.add(msg_ia)
                db.session.commit()
                socketio.emit('nova_mensagem', {'id': msg_ia.id, 'sessao_id': sessao_id, 'remetente_nome': remetente_resposta, 'texto': resposta_final, 'lida': False}, to=room)

@socketio.on('atendente_aceita_chat')
def handle_atendente_aceita_chat(data):
    sessao_id = data.get('sessao_id')
    nome_atendente = data.get('nome_atendente')
    
    sessao = ChatSessao.query.get(sessao_id)
    atendente = Atendente.query.filter_by(nome=nome_atendente).first()
    
    if sessao and atendente and sessao.status == 'aguardando_atendente':
        sessao.status = 'ativo_humano'
        sessao.atendente_id = atendente.id
        atendente.status = 'ocupado'
        db.session.commit()
        
        room_name = f"sessao_{sessao_id}"
        atendente_sid = atendentes_sids.get(atendente.id)
        if not atendente_sid: return
            
        join_room(room_name, sid=atendente_sid)
        
        historico = Mensagem.query.filter_by(sessao_id=sessao_id).order_by(Mensagem.timestamp.asc()).all()
        historico_formatado = [{'id': m.id, 'remetente_nome': m.remetente_nome, 'texto': m.texto, 'lida': m.lida} for m in historico]
        
        emit('voce_assumiu_o_chat', {
            'sessao_id': sessao.id,
            'cliente_nome': sessao.cliente.nome,
            'room': room_name,
            'historico': historico_formatado
        }, to=atendente_sid)
        
        msg_sistema = f"Você foi conectado com o atendente {atendente.nome}."
        socketio.emit('nova_mensagem', {'id': -1, 'sessao_id': sessao_id, 'remetente_nome': 'Sistema', 'texto': msg_sistema}, to=room_name)
        socketio.emit('atendente_conectou', {'atendente_nome': atendente.nome}, to=room_name)
        socketio.emit('remover_cliente_da_fila', {'sessao_id': sessao_id}, broadcast=True)

@socketio.on('encerrar_chat')
def handle_encerrar_chat(data):
    sessao_id = data.get('sessao_id')
    nome_atendente = data.get('nome_atendente')
    sessao = ChatSessao.query.get(sessao_id)
    if not sessao or sessao.status != 'ativo_humano': return

    sessao.status = 'encerrado'
    atendente = sessao.atendente
    if atendente:
        outras_sessoes_ativas = ChatSessao.query.filter(ChatSessao.atendente_id == atendente.id, ChatSessao.status == 'ativo_humano', ChatSessao.id != sessao_id).count()
        if outras_sessoes_ativas == 0:
            atendente.status = 'online'
    db.session.commit()
    
    room_name = f"sessao_{sessao_id}"
    mensagem_final = f"O atendimento foi encerrado pelo atendente {nome_atendente}. Obrigado!"
    msg_sistema = Mensagem(sessao_id=sessao_id, remetente_tipo='sistema', remetente_nome='Sistema', texto=mensagem_final)
    db.session.add(msg_sistema)
    db.session.commit()
    
    socketio.emit('chat_encerrado', {'sessao_id': sessao_id, 'mensagem': mensagem_final}, to=room_name)
    print(f"Sessão {sessao_id} encerrada.")

@socketio.on('start_typing')
def handle_start_typing(data):
    room = f"sessao_{data['sessao_id']}"
    emit('start_typing', {'remetente_nome': data['remetente_nome']}, to=room, include_self=False)

@socketio.on('stop_typing')
def handle_stop_typing(data):
    room = f"sessao_{data['sessao_id']}"
    emit('stop_typing', {'remetente_nome': data['remetente_nome']}, to=room, include_self=False)

@socketio.on('mensagens_visualizadas')
def handle_mensagens_visualizadas(data):
    sessao_id = data.get('sessao_id')
    visualizador_nome = data.get('visualizador_nome')
    sessao = ChatSessao.query.get(sessao_id)
    if not sessao: return

    mensagens_para_marcar = Mensagem.query.filter(Mensagem.sessao_id == sessao_id, Mensagem.remetente_nome != visualizador_nome, Mensagem.lida == False).all()
    if not mensagens_para_marcar: return

    ids_marcados = [m.id for m in mensagens_para_marcar]
    for msg in mensagens_para_marcar:
        msg.lida = True
    db.session.commit()

    remetente = None
    if sessao.cliente and sessao.cliente.nome != visualizador_nome:
        remetente = sessao.cliente
    elif sessao.atendente and sessao.atendente.nome != visualizador_nome:
        remetente = sessao.atendente
    
    remetente_sid = None
    if isinstance(remetente, Cliente):
        remetente_sid = remetente.session_id
    elif isinstance(remetente, Atendente):
        remetente_sid = atendentes_sids.get(remetente.id)

    if remetente_sid:
        socketio.emit('mensagens_foram_lidas', {'sessao_id': sessao_id, 'ids_mensagens': ids_marcados}, to=remetente_sid)

# --- Inicialização ---
def criar_dados_iniciais():
    with app.app_context():
        db.create_all()
        if not Atendente.query.filter_by(nome='Admin').first():
            senha_hash = bcrypt.hashpw('123'.encode('utf-8'), bcrypt.gensalt())
            atendente_teste = Atendente(nome='Admin', senha=senha_hash.decode('utf-8'), status='offline')
            db.session.add(atendente_teste)
            db.session.commit()
            print("Atendente 'Admin' criado.")
        
        if Faq.query.count() == 0:
            faqs = [
                Faq(palavras_chave='preço,valor,custo', resposta='Nossos planos começam em R$ 49,90. Veja mais em nosso site.'),
                Faq(palavras_chave='horário,atendimento', resposta='Atendemos das 9h às 18h, de segunda a sexta.'),
                Faq(palavras_chave='pagamento,cartão,boleto', resposta='Aceitamos cartão de crédito e boleto bancário.'),
                Faq(palavras_chave='cancelar,cancelamento', resposta='Você pode cancelar sua assinatura a qualquer momento no seu painel.')
            ]
            db.session.bulk_save_objects(faqs)
            db.session.commit()
            print("Tabela de FAQ populada.")

if __name__ == '__main__':
    criar_dados_iniciais()
    print("Iniciando servidor Flask-SocketIO na porta 5000...")
    socketio.run(app, host='0.0.0.0', port=5000, debug=True)
