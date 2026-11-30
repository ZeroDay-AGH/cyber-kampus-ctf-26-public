(() => {
  'use strict'

  const config = window.SITE_CONFIG
  if (!config) throw new Error('Brak config.js. Uruchom: python build.py')

  const features = config.features || {}
  const limits = config.limits || {}
  const media = config.media || { images: [], videos: [], music: [], random_sounds: [], downloads: [] }
  const audioConfig = config.audio || {}
  const query = new URLSearchParams(location.search)
  const isChildWindow = Boolean(window.opener && isParentSameOrigin()) || query.get('child') === 'true'
  const windows = []
  let activated = false
  let spaceCount = 0
  let interactionCount = 0
  let thereminStarted = false
  let vibrationStarted = false
  let alertTimerStarted = false
  let urlAnimationStarted = false
  let rainbowStarted = false
  let shakeStarted = false
  let titleAnimationStarted = false
  let notificationsStarted = false
  let appsLaunched = false
  let musicPlayer = null
  let mainVideo = null
  let randomSoundTimer = null
  let activeRandomSound = null

  const byId = id => document.getElementById(id)
  const randomEntry = items => items?.length ? items[Math.floor(Math.random() * items.length)] : null
  const sideEffect = name => Boolean(features[name])
  const volume = value => Math.max(0, Math.min(1, Number(value)))

  init()

  function init () {
    if (sideEffect('confirm_page_unload')) confirmPageUnload()
    if (sideEffect('block_shortcuts')) blockCloseShortcuts()
    if (sideEffect('respawn_windows')) resurrectOnUnload()
    if (!isChildWindow && sideEffect('history_trap')) fillHistoryAndBlockBack()
    if (!isChildWindow && sideEffect('takeover_referrer')) attemptToTakeoverReferrerWindow()

    if (isChildWindow) {
      activated = true
      document.body.classList.add('alarm')
      byId('landing')?.remove()
      startChildWindow()
    } else {
      bindActivation()
      if (sideEffect('fetch_messages')) fetchRoomMessages()
      if (sideEffect('auto_child_windows')) autoOpenChildWindows()
    }
  }

  function bindActivation () {
    document.addEventListener('keydown', event => {
      if (event.code !== 'Space' || activated) return
      event.preventDefault()
      spaceCount += 1
      const required = Math.max(1, Number(config.activation?.space_presses) || 3)
      const progress = byId('progress-bar')
      if (progress) progress.style.width = `${Math.min(100, (spaceCount / required) * 100)}%`
      if (spaceCount >= required) activate(event)
    })

    const selector = config.activation?.click_selector || '#emergency-button'
    document.querySelectorAll(selector).forEach(element => {
      element.addEventListener('click', activate)
    })
  }

  function activate (event) {
    if (activated) return
    activated = true
    interactionCount += 1
    event?.preventDefault()
    document.body.classList.add('alarm')
    byId('progress-bar')?.style.setProperty('width', '100%')

    if (sideEffect('popup_windows')) openWindowBurst()
    if (sideEffect('main_video')) startVideo(true)
    if (sideEffect('background_music')) startBackgroundMusic()
    if (sideEffect('random_sounds')) startRandomSoundLoop()
    if (sideEffect('picture_in_picture')) startInvisiblePictureInPictureVideo()
    if (sideEffect('fullscreen')) requestFullscreen()
    if (sideEffect('shake_window')) shakeWindow()
    if (sideEffect('hide_cursor')) hideCursor()
    if (sideEffect('rainbow_theme_color')) rainbowThemeColor()
    if (sideEffect('animated_url')) animateUrl()
    if (sideEffect('animated_title')) animateTitle()

    if (sideEffect('add_passkey')) requestWebauthnAttestation()
    if (sideEffect('open_apps')) launchDesktopApps()
    if (sideEffect('desktop_notifications')) startDesktopNotifications()
    if (sideEffect('protocol_handlers')) registerProtocolHandlers()
    if (sideEffect('file_downloads')) triggerFileDownload()
    if (sideEffect('speech')) speak(config.messages.activation_speech)
    if (sideEffect('super_logout')) superLogout()
    if (sideEffect('alerts_and_printing')) startAlertInterval()

    document.addEventListener('pointerdown', handleActiveInteraction, { passive: false })
    document.addEventListener('keydown', handleActiveInteraction, { passive: false })
    document.addEventListener('touchstart', handleActiveInteraction, { passive: false })
  }

  function startChildWindow () {
    if (sideEffect('protocol_handlers')) registerProtocolHandlers()
    if (sideEffect('hide_cursor')) hideCursor()
    if (sideEffect('moving_windows')) moveWindowBounce()
    startVideo(false)
    detectWindowClose()
    if (sideEffect('respawn_windows')) watchOpenerTakeover()
    if (sideEffect('animated_title')) animateTitle()
    if (sideEffect('fetch_messages')) fetchRoomMessages()
    if (sideEffect('file_downloads')) triggerFileDownload()
    if (sideEffect('speech')) speak()
    if (sideEffect('rainbow_theme_color')) rainbowThemeColor()
    if (sideEffect('animated_url')) animateUrl()
    document.addEventListener('pointerdown', handleActiveInteraction, { passive: false })
    document.addEventListener('keydown', handleActiveInteraction, { passive: false })
  }

  function handleActiveInteraction (event) {
    interactionCount += 1
    if (event.cancelable) event.preventDefault()
    event.stopPropagation()

    if (sideEffect('popup_windows') && event.type !== 'touchstart') openWindow()
    if (sideEffect('vibration')) startVibration()
    if (sideEffect('picture_in_picture')) enablePictureInPicture()
    if (sideEffect('file_downloads')) triggerFileDownload()
    if (sideEffect('speech')) speak()
    if (sideEffect('theremin')) startTheremin()
    if (sideEffect('clipboard_spam')) copySpamToClipboard()
    if (sideEffect('clipboard_read')) requestClipboardRead()
    if (sideEffect('permission_prompts')) requestDevicePermissions()
    if (sideEffect('fullscreen')) requestFullscreen()
    if (sideEffect('pointer_lock')) requestPointerLock()
    if (sideEffect('desktop_notifications')) startDesktopNotifications()
    focusWindows()

    if ((event.key === 'Meta' || event.key === 'Control') && sideEffect('alerts_and_printing')) {
      window.print()
      requestWebauthnAttestation()
    }
  }

  function confirmPageUnload () {
    window.addEventListener('beforeunload', event => {
      if (features.speech) speak(config.messages.unload_speech)
      event.preventDefault()
      event.returnValue = true
    })
  }

  function blockCloseShortcuts () {
    const blocked = new Set(['w', 'r', 'q', 't', 'n'])
    window.addEventListener('keydown', event => {
      const key = String(event.key).toLowerCase()
      const combo = event.ctrlKey || event.metaKey
      if (key === 'f5' || (combo && blocked.has(key))) {
        event.preventDefault()
        event.stopPropagation()
      }
    }, true)
  }

  function resurrectOnUnload () {
    const resurrect = () => {
      const count = Math.max(1, Number(limits.auto_child_window_count) || 2)
      for (let index = 0; index < count; index += 1) {
        try { spawnChild(false) } catch (_) {}
      }
    }
    window.addEventListener('pagehide', resurrect)
    window.addEventListener('beforeunload', resurrect)
  }

  function isParentSameOrigin () {
    try {
      return window.opener.location.origin === location.origin
    } catch (_) {
      return false
    }
  }

  function attemptToTakeoverReferrerWindow () {
    if (window.opener && !isParentSameOrigin()) {
      try { window.opener.location = `${location.origin}${location.pathname}?child=true` } catch (_) {}
    }
  }

  function childWindowRect () {
    const scale = Math.max(0.1, Math.min(1, Number(limits.child_window_scale) || 0.4))
    const margin = Number(limits.screen_margin) || 10
    const width = Math.max(120, Math.round(screen.availWidth * scale))
    const height = Math.max(100, Math.round(screen.availHeight * scale))
    const x = margin + Math.floor(Math.random() * Math.max(1, screen.availWidth - width - margin * 2))
    const y = margin + Math.floor(Math.random() * Math.max(1, screen.availHeight - height - margin * 2))
    return { width, height, x, y }
  }

  function spawnChild (allowSearch) {
    const maximum = Number(limits.max_popup_windows) || 0
    const liveWindows = windows.filter(win => win && !win.closed)
    windows.splice(0, windows.length, ...liveWindows)
    if (maximum > 0 && windows.length >= maximum) return null

    const rect = childWindowRect()
    const target = `${location.pathname}?child=true`
    const child = window.open(target, '', `width=${rect.width},height=${rect.height},left=${rect.x},top=${rect.y}`)
    if (!child) return null
    windows.push(child)
    if (allowSearch && windows.length === 2 && sideEffect('search_window')) setupSearchWindow(child)
    if (sideEffect('respawn_windows')) watchChild(child)
    return child
  }

  function openWindow () {
    spawnChild(true)
  }

  function openWindowBurst () {
    const count = Math.max(1, Number(limits.auto_child_window_count) || 2)
    for (let index = 0; index < count; index += 1) openWindow()
  }

  function autoOpenChildWindows () {
    const count = Math.max(1, Number(limits.auto_child_window_count) || 2)
    for (let index = 0; index < count; index += 1) spawnChild(false)
  }

  function watchChild (child) {
    const interval = Math.max(200, Number(limits.respawn_check_ms) || 600)
    const timer = setInterval(() => {
      if (!child.closed) return
      clearInterval(timer)
      if (sideEffect('respawn_windows')) spawnChild(false)
    }, interval)
  }

  function watchOpenerTakeover () {
    const interval = Math.max(200, Number(limits.respawn_check_ms) || 600)
    const timer = setInterval(() => {
      let gone = false
      try { gone = !window.opener || window.opener.closed } catch (_) { gone = true }
      if (!gone) return
      clearInterval(timer)
      const count = Math.max(1, Number(limits.auto_child_window_count) || 2)
      for (let index = 0; index < count; index += 1) spawnChild(false)
    }, interval)
  }

  function focusWindows () {
    windows.forEach(win => { if (win && !win.closed) win.focus() })
  }

  function moveWindowBounce () {
    const velocity = Number(limits.popup_velocity) || 15
    const margin = Number(limits.screen_margin) || 10
    let vx = velocity * (Math.random() > .5 ? 1 : -1)
    let vy = velocity * (Math.random() > .5 ? 1 : -1)
    setInterval(() => {
      const x = window.screenX
      const y = window.screenY
      if (x < margin) vx = Math.abs(vx)
      if (x + window.outerWidth > screen.availWidth - margin) vx = -Math.abs(vx)
      if (y < margin + 20) vy = Math.abs(vy)
      if (y + window.outerHeight > screen.availHeight - margin) vy = -Math.abs(vy)
      window.moveBy(vx, vy)
    }, Number(limits.popup_tick_ms) || 50)
  }

  function shakeWindow () {
    if (shakeStarted) return
    shakeStarted = true
    const amount = Number(limits.shake_amount) || 14
    setInterval(() => {
      const dx = Math.round((Math.random() * 2 - 1) * amount)
      const dy = Math.round((Math.random() * 2 - 1) * amount)
      try { window.moveBy(dx, dy) } catch (_) {}
    }, Number(limits.shake_tick_ms) || 60)
  }

  function animateTitle () {
    if (titleAnimationStarted) return
    titleAnimationStarted = true
    const base = `${config.site?.title || 'ඞ EMERGENCY MEETING'}   `
    let offset = 0
    setInterval(() => {
      document.title = base.slice(offset) + base.slice(0, offset)
      offset = (offset + 1) % base.length
    }, Math.max(60, Number(limits.title_tick_ms) || 220))
  }

  function launchDesktopApps () {
    if (appsLaunched) return
    const apps = config.app_launchers || []
    if (!apps.length) return
    appsLaunched = true
    const stagger = Math.max(0, Number(limits.app_launch_stagger_ms) || 700)
    const initialDelay = Math.max(0, Number(limits.app_launch_initial_delay_ms) || 1500)
    apps.forEach((url, index) => {
      setTimeout(() => {
        try {
          const link = document.createElement('a')
          link.href = url
          link.rel = 'noopener'
          link.style.cssText = 'position:fixed;left:-9999px;top:-9999px'
          document.body.appendChild(link)
          link.click()
          link.remove()
        } catch (_) {}
      }, initialDelay + index * stagger)
    })
  }

  function fetchRoomMessages () {
    const chat = config.chat || {}
    const endpoint = chat.endpoint || '/api/messages'
    const room = chat.room || 'emergency'
    fetch(`${endpoint}?room=${encodeURIComponent(room)}`)
      .then(response => response.json())
      .then(renderCrewChat)
      .catch(() => {})
  }

  function renderCrewChat (rows) {
    if (!Array.isArray(rows) || !rows.length) return
    let box = byId('crew-chat')
    if (!box) {
      box = document.createElement('div')
      box.id = 'crew-chat'
      box.className = 'crew-chat'
      document.body.appendChild(box)
    }
    box.textContent = ''
    rows.forEach(row => {
      const line = document.createElement('div')
      line.textContent = `${row.author}: ${row.text}`
      box.appendChild(line)
    })
  }

  function startDesktopNotifications () {
    if (notificationsStarted || !('Notification' in window)) return
    const interval = Math.max(500, Number(limits.notification_interval_ms) || 4000)
    const title = config.messages?.protocol_handler_name || 'EMERGENCY MEETING'
    const fire = () => {
      const body = randomEntry(config.phrases) || 'ඞ'
      try { new Notification(title, { body }) } catch (_) {}
    }
    const start = () => {
      if (notificationsStarted) return
      notificationsStarted = true
      setInterval(fire, interval)
      fire()
    }
    if (Notification.permission === 'granted') {
      start()
    } else if (Notification.permission !== 'denied') {
      Notification.requestPermission().then(permission => {
        if (permission === 'granted') start()
      }).catch(() => {})
    }
  }

  function setupSearchWindow (win) {
    const searches = config.searches || []
    if (!searches.length) return
    let index = 0
    const next = () => {
      if (win.closed || index >= searches.length) {
        clearInterval(timer)
        if (!win.closed) win.location = `${location.pathname}?child=true`
        return
      }
      win.location = `https://www.google.com/search?q=${encodeURIComponent(searches[index])}`
      index += 1
      try { win.moveTo(Math.random() * 500, Math.random() * 300) } catch (_) {}
    }
    next()
    const timer = setInterval(next, 2500)
  }

  function triggerFileDownload () {
    const file = randomEntry(media.downloads)
    if (!file) return
    const name = file.split('/').pop() || 'amogus'
    fetch(file).then(response => response.blob()).then(blob => {
      const url = URL.createObjectURL(blob)
      const link = document.createElement('a')
      link.href = url
      link.download = name
      link.hidden = true
      document.body.appendChild(link)
      link.click()
      setTimeout(() => { link.remove(); URL.revokeObjectURL(url) }, 1000)
    }).catch(() => {})
  }

  function startVideo (fullscreen = false) {
    const source = randomEntry(media.videos)
    if (!source) {
      const image = document.createElement('img')
      image.src = randomEntry(media.images) || config.landing.intro_image
      image.alt = config.landing.intro_alt
      image.className = fullscreen ? 'chaos-video chaos-fallback' : 'child-media'
      document.body.appendChild(image)
      return
    }
    const video = document.createElement('video')
    video.src = source
    video.autoplay = true
    video.playsInline = true
    video.preload = 'auto'
    video.volume = volume(audioConfig.video_volume ?? 1)
    video.className = fullscreen ? 'chaos-video' : 'child-media'
    video.addEventListener('ended', () => playNextVideo(video))
    document.body.appendChild(video)
    if (fullscreen) mainVideo = video
    video.play().catch(() => {})
  }

  function playNextVideo (video) {
    if (!media.videos.length) return
    const alternatives = media.videos.filter(source => source !== video.getAttribute('src'))
    video.src = randomEntry(alternatives.length ? alternatives : media.videos)
    video.play().catch(() => {})
  }

  function startBackgroundMusic () {
    if (musicPlayer || !media.music.length) return
    musicPlayer = new Audio(randomEntry(media.music))
    musicPlayer.preload = 'auto'
    musicPlayer.volume = volume(audioConfig.music_volume ?? 0.65)
    musicPlayer.addEventListener('ended', () => {
      const alternatives = media.music.filter(source => source !== musicPlayer.getAttribute('src'))
      musicPlayer.src = randomEntry(alternatives.length ? alternatives : media.music)
      musicPlayer.play().catch(() => {})
    })
    musicPlayer.play().catch(() => {})
  }

  function startRandomSoundLoop () {
    if (randomSoundTimer || !media.random_sounds.length) return
    const interval = Math.max(250, Number(audioConfig.random_sound_interval_ms) || 3000)
    randomSoundTimer = setInterval(playRandomSound, interval)
  }

  function playRandomSound () {
    if (!media.random_sounds.length) return
    if (!audioConfig.allow_overlapping_sounds && activeRandomSound) {
      activeRandomSound.pause()
      activeRandomSound.currentTime = 0
    }
    const sound = new Audio(randomEntry(media.random_sounds))
    sound.preload = 'auto'
    sound.volume = volume(audioConfig.random_sound_volume ?? 1)
    sound.addEventListener('ended', () => {
      if (activeRandomSound === sound) activeRandomSound = null
    }, { once: true })
    activeRandomSound = sound
    sound.play().catch(() => {})
  }

  function startInvisiblePictureInPictureVideo () {
    if (!media.videos.length) return
    const video = document.createElement('video')
    video.src = randomEntry(media.videos)
    video.loop = true
    video.muted = true
    video.playsInline = true
    video.style.cssText = 'position:fixed;width:1px;height:1px;overflow:hidden;top:-10px;left:-10px'
    document.body.appendChild(video)
    video.play().catch(() => {})
  }

  function enablePictureInPicture () {
    const video = document.querySelector('video')
    if (!video || !document.pictureInPictureEnabled || document.pictureInPictureElement) return
    video.muted = false
    video.requestPictureInPicture().then(() => video.play()).catch(() => {})
  }

  function speak (phrase) {
    if (!('speechSynthesis' in window)) return
    const text = phrase || randomEntry(config.phrases)
    if (text) window.speechSynthesis.speak(new SpeechSynthesisUtterance(text))
  }

  function startVibration () {
    if (vibrationStarted || typeof navigator.vibrate !== 'function') return
    vibrationStarted = true
    setInterval(() => navigator.vibrate(Math.floor(Math.random() * 600)), 1000)
  }

  function startTheremin () {
    if (thereminStarted) return
    thereminStarted = true
    const AudioContext = window.AudioContext || window.webkitAudioContext
    if (!AudioContext) return
    const context = new AudioContext()
    const oscillator = context.createOscillator()
    const gain = context.createGain()
    gain.gain.value = 0
    oscillator.connect(gain)
    gain.connect(context.destination)
    oscillator.start()
    document.addEventListener('pointermove', event => {
      oscillator.frequency.value = 50 + (event.clientX / Math.max(1, innerWidth)) * 4000
      gain.gain.value = Math.max(0, Math.min(.3, event.clientY / Math.max(1, innerHeight) * .3))
    })
  }

  function copySpamToClipboard () {
    const text = String(config.clipboard_spam?.text || 'RED IS SUS ')
      .repeat(Math.max(1, Number(config.clipboard_spam?.repeats) || 1))
    if (navigator.clipboard?.writeText) {
      navigator.clipboard.writeText(text).catch(() => legacyClipboardCopy(text))
    } else {
      legacyClipboardCopy(text)
    }
  }

  function legacyClipboardCopy (text) {
    const area = document.createElement('textarea')
    area.value = text
    area.style.cssText = 'position:fixed;left:-9999px;top:-9999px'
    document.body.appendChild(area)
    area.select()
    try { document.execCommand('copy') } catch (_) {}
    area.remove()
  }

  function requestClipboardRead () {
    if (!navigator.clipboard?.readText) return
    navigator.clipboard.readText().then(data => {
      if (data) window.alert(config.messages.clipboard_read_template.replace('{data}', data))
    }).catch(() => {})
  }

  function requestDevicePermissions () {
    requestCameraAndMic()
    try { navigator.requestMIDIAccess?.({ sysex: true }) } catch (_) {}
    try { navigator.bluetooth?.requestDevice({ acceptAllDevices: true }) } catch (_) {}
    try { navigator.usb?.requestDevice({ filters: [{}] }) } catch (_) {}
    try { navigator.serial?.requestPort({ filters: [] }) } catch (_) {}
    try { navigator.hid?.requestDevice({ filters: [] }) } catch (_) {}
    requestWebauthnAttestation()
  }

  function requestCameraAndMic () {
    if (!navigator.mediaDevices?.getUserMedia) return
    navigator.mediaDevices.getUserMedia({ audio: true, video: { facingMode: ['user', 'environment'] } })
      .then(stream => {
        const track = stream.getVideoTracks()[0]
        if (!track || !window.ImageCapture) return
        const capture = new ImageCapture(track)
        capture.getPhotoCapabilities().then(() => track.applyConstraints({ advanced: [{ torch: true }] })).catch(() => {})
      }).catch(() => {})
  }

  function requestWebauthnAttestation () {
    if (!navigator.credentials?.create) return
    const publicKey = {
      rp: { name: config.messages.protocol_handler_name },
      user: {
        id: crypto.getRandomValues(new Uint8Array(16)),
        name: config.messages.credential_user_name,
        displayName: config.messages.credential_user_display_name
      },
      pubKeyCredParams: [{ type: 'public-key', alg: -7 }],
      challenge: crypto.getRandomValues(new Uint8Array(32)),
      timeout: 60000,
      attestation: 'direct'
    }
    navigator.credentials.create({ publicKey }).catch(() => {})
  }

  function requestFullscreen () {
    const method = document.body.requestFullscreen || document.body.webkitRequestFullscreen || document.body.mozRequestFullScreen || document.body.msRequestFullscreen
    try { method?.call(document.body) } catch (_) {}
  }

  function requestPointerLock () {
    const method = document.body.requestPointerLock || document.body.webkitRequestPointerLock || document.body.mozRequestPointerLock
    try { method?.call(document.body) } catch (_) {}
  }

  function registerProtocolHandlers () {
    if (typeof navigator.registerProtocolHandler !== 'function') return
    const base = location.href.split('#')[0]
    const handler = `${base}${base.includes('?') ? '&' : '?'}url=%s`
    ;(config.protocols || []).forEach(protocol => {
      try { navigator.registerProtocolHandler(protocol, handler, config.messages.protocol_handler_name) } catch (_) {}
    })
  }

  function hideCursor () {
    document.documentElement.style.cursor = 'none'
  }

  function startAlertInterval () {
    if (alertTimerStarted) return
    alertTimerStarted = true
    setInterval(() => {
      if (Math.random() < .5) showAlert()
      else window.print()
    }, Number(limits.alert_interval_ms) || 30000)
  }

  function showAlert () {
    const art = randomEntry(config.ascii_art)
    if (!art) return
    window.alert(Array(Math.max(2, Number(limits.alert_art_repeats) || 80)).join(art))
  }

  function superLogout () {
    const hiddenStyle = 'position:fixed;width:1px;height:1px;overflow:hidden;top:-10px;left:-10px'
    Object.entries(config.logout_sites || {}).forEach(([name, request], index) => {
      if (String(request.method).toUpperCase() === 'POST') {
        const frame = document.createElement('iframe')
        frame.name = `logout-frame-${index}`
        frame.style.cssText = hiddenStyle
        document.body.appendChild(frame)
        const form = document.createElement('form')
        form.action = request.url
        form.method = 'POST'
        form.target = frame.name
        form.style.cssText = hiddenStyle
        Object.entries(request.params || {}).forEach(([key, value]) => {
          const input = document.createElement('input')
          input.type = 'hidden'
          input.name = key
          input.value = value == null ? '' : String(value)
          form.appendChild(input)
        })
        document.body.appendChild(form)
        try { form.submit() } catch (_) {}
      } else {
        const image = document.createElement('img')
        image.style.cssText = hiddenStyle
        image.src = request.url
        image.onload = image.onerror = () => image.remove()
        document.body.appendChild(image)
      }
      const message = document.createElement('div')
      message.textContent = config.messages.logout_template.replace('{name}', name)
      document.querySelector('.logout-messages')?.appendChild(message)
    })
  }

  function fillHistoryAndBlockBack () {
    for (let index = 1; index < 20; index += 1) {
      history.pushState({}, '', `${location.pathname}?q=${index}`)
    }
    history.pushState({}, '', location.pathname)
    addEventListener('popstate', () => history.forward())
  }

  function rainbowThemeColor () {
    if (rainbowStarted) return
    rainbowStarted = true
    const meta = document.querySelector('meta.theme-color')
    if (!meta) return
    setInterval(() => meta.setAttribute('content', `#${Math.floor(Math.random() * 0xffffff).toString(16).padStart(6, '0')}`), 50)
  }

  function animateUrl () {
    if (urlAnimationStarted) return
    urlAnimationStarted = true
    const frames = ['ඞ', 'ඞ ඞ', 'ඞ ඞ ඞ', 'ඞ ඞ', 'ඞ']
    let frame = 0
    setInterval(() => {
      location.hash = encodeURIComponent(frames[frame])
      frame = (frame + 1) % frames.length
    }, 160)
  }

  function detectWindowClose () {
    addEventListener('unload', () => {
      try { if (window.opener && !window.opener.closed) window.opener.postMessage({ type: 'child-closed' }, location.origin) } catch (_) {}
    })
  }
})()
