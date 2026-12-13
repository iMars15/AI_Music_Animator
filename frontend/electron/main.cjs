const { app, BrowserWindow, dialog } = require('electron')
const { spawn, execFile } = require('node:child_process')
const fs = require('node:fs')
const http = require('node:http')
const net = require('node:net')
const path = require('node:path')

let backendProcess
let mainWindow
let quitting = false

function findFreePort() {
  return new Promise((resolve, reject) => {
    const server = net.createServer()
    server.once('error', reject)
    server.listen(0, '127.0.0.1', () => {
      const { port } = server.address()
      server.close((error) => error ? reject(error) : resolve(port))
    })
  })
}

function bundledPaths() {
  if (app.isPackaged) {
    return {
      executable: path.join(process.resourcesPath, 'backend', 'AI-Music-Animator-Backend.exe'),
      frontend: path.join(process.resourcesPath, 'frontend'),
      ffmpeg: path.join(process.resourcesPath, 'ffmpeg', 'ffmpeg.exe'),
      pythonArgs: [],
      cwd: app.getPath('userData'),
    }
  }

  const projectRoot = path.resolve(__dirname, '..', '..')
  const python = process.env.AMA_PYTHON || path.join(projectRoot, '.venv', 'Scripts', 'python.exe')
  return {
    executable: python,
    frontend: path.join(projectRoot, 'frontend', 'dist'),
    ffmpeg: path.join(projectRoot, '.tools', 'ffmpeg-8.1.1-essentials_build', 'bin', 'ffmpeg.exe'),
    pythonArgs: ['-m', 'uvicorn', 'backend.api:app'],
    cwd: projectRoot,
  }
}

function startBackend(port) {
  const paths = bundledPaths()
  const userData = app.getPath('userData')
  const modelDir = path.join(userData, 'models')
  const outputDir = path.join(userData, 'videos')
  fs.mkdirSync(modelDir, { recursive: true })
  fs.mkdirSync(outputDir, { recursive: true })

  const logPath = path.join(userData, 'backend.log')
  const log = fs.createWriteStream(logPath, { flags: 'a' })
  backendProcess = spawn(paths.executable, paths.pythonArgs, {
    cwd: paths.cwd,
    windowsHide: true,
    stdio: ['ignore', 'pipe', 'pipe'],
    env: {
      ...process.env,
      AI_MUSIC_ANIMATOR_PORT: String(port),
      AI_MUSIC_ANIMATOR_FRONTEND_DIR: paths.frontend,
      AI_MUSIC_ANIMATOR_FFMPEG: paths.ffmpeg,
      AI_MUSIC_ANIMATOR_MODEL_DIR: modelDir,
      AI_MUSIC_ANIMATOR_OUTPUT_DIR: outputDir,
      PYTHONPATH: paths.cwd,
    },
  })
  backendProcess.stdout.pipe(log)
  backendProcess.stderr.pipe(log)
  backendProcess.once('error', (error) => log.write(`Backend launch error: ${error.stack || error}\n`))
  return backendProcess
}

function waitForBackend(port) {
  const address = `http://127.0.0.1:${port}/api/health`
  const deadline = Date.now() + 120_000

  return new Promise((resolve, reject) => {
    const check = () => {
      if (quitting) return reject(new Error('Application is closing.'))
      if (backendProcess?.exitCode !== null && backendProcess?.exitCode !== undefined) {
        return reject(new Error(`Backend exited with code ${backendProcess.exitCode}.`))
      }
      if (Date.now() >= deadline) return reject(new Error('Backend startup timed out.'))

      const request = http.get(address, (response) => {
        response.resume()
        if (response.statusCode === 200) resolve()
        else setTimeout(check, 350)
      })
      request.setTimeout(1_500, () => request.destroy(new Error('Health check timed out.')))
      request.once('error', () => setTimeout(check, 350))
    }
    check()
  })
}

async function openApplication() {
  const port = await findFreePort()
  startBackend(port)
  await waitForBackend(port)

  mainWindow = new BrowserWindow({
    width: 1440,
    height: 980,
    minWidth: 960,
    minHeight: 700,
    show: false,
    autoHideMenuBar: true,
    webPreferences: {
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
    },
  })
  mainWindow.webContents.setWindowOpenHandler(() => ({ action: 'deny' }))
  mainWindow.once('ready-to-show', () => mainWindow.show())
  await mainWindow.loadURL(`http://127.0.0.1:${port}/`)
}

function stopBackend() {
  if (!backendProcess || backendProcess.exitCode !== null) return
  if (process.platform === 'win32' && backendProcess.pid) {
    execFile('taskkill', ['/pid', String(backendProcess.pid), '/T', '/F'], { windowsHide: true })
  } else {
    backendProcess.kill('SIGTERM')
  }
}

app.whenReady().then(async () => {
  try {
    await openApplication()
  } catch (error) {
    await dialog.showMessageBox({
      type: 'error',
      title: 'AI Music Animator',
      message: 'Не удалось запустить локальный обработчик приложения.',
      detail: `${error.message}\n\nЖурнал: ${path.join(app.getPath('userData'), 'backend.log')}`,
    })
    app.quit()
  }
})

app.on('before-quit', () => {
  quitting = true
  stopBackend()
})

app.on('window-all-closed', () => app.quit())
