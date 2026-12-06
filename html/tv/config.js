// Ajusta aquí los accesos directos y la URL del estado de DeepWatch.
window.MATRIX_CONFIG = {
  // Texto de estado de la IA de DeepWatch (vacío = ocultar).
  // Como página servida por nginx basta la ruta relativa; como app instalada
  // en la TV pon la IP del servidor, p.ej. "http://192.168.1.50/ai_status.txt".
  statusUrl: "../ai_status.txt",
  apps: [
    { label: "TV",        id: "com.webos.app.livetv" },
    { label: "YOUTUBE",   id: "youtube.leanback.v4" },
    { label: "NETFLIX",   id: "netflix" },
    { label: "PRIME",     id: "amazon" },
    { label: "DISNEY+",   id: "com.disney.disneyplus-prod" },
    { label: "HDMI 1",    id: "com.webos.app.hdmi1" },
    { label: "HDMI 2",    id: "com.webos.app.hdmi2" },
    { label: "NAVEGADOR", id: "com.webos.app.browser" },
    { label: "AJUSTES",   id: "com.palm.app.settings" }
  ]
};
