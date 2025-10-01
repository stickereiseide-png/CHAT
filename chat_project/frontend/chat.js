document.addEventListener('DOMContentLoaded', () => {
    const socket = io('http://localhost:5000' ); // Lembre-se de trocar no Codespaces

    const urlParams = new URLSearchParams(window.location.search);
    const userType = urlParams.get('tipo') || localStorage.getItem('userType');
    let username = localStorage.getItem('username');
    
    let conversas = {}; 
    let sessaoAtivaId = null;
    let typingTimeout = null;

    // --- Elementos da UI ---
    const clienteLoginContainer = document.getElementById('cliente-login-container');
    const chatContainer = document.getElementById('chat-container');
    const messageInput = document.getElementById('message-input');
    const sendButton = document.getElementById('send-button');
    const messagesDiv = document.getElementById('messages');
    const chatWithName = document.getElementById('chat-with-name');
    const atendentePainel = document.getElementById('atendente-painel');
    const mainChat = document.getElementById('main-chat');
    const listaEsperaUl = document.getElementById('lista-espera');
    const minhasConversasUl = document.getElementById('minhas-conversas');
    const encerrarChatButton = document.getElementById('encerrar-chat-button');
    const typingIndicator = document.getElementById('typing-indicator');
    const typingUser = document.getElementById('typing-user');

    // --- Lógica de Inicialização ---
    if (userType === 'cliente') {
        if (clienteLoginContainer) {
            clienteLoginContainer.style.display = 'block';
            document.getElementById('iniciar-
