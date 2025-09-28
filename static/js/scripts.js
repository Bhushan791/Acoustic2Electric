class GuitarTransformer {
  constructor() {
    this.currentFileId = null
    this.mediaRecorder = null
    this.recordedChunks = []
    this.isRecording = false

    this.initializeElements()
    this.bindEvents()
    this.updateParameterDisplays()
  }

  initializeElements() {
    this.elements = {
      audioFile: document.getElementById("audioFile"),
      uploadBtn: document.getElementById("uploadBtn"),
      recordBtn: document.getElementById("recordBtn"),
      stopBtn: document.getElementById("stopBtn"),
      processBtn: document.getElementById("processBtn"),
      downloadBtn: document.getElementById("downloadBtn"),
      rejectBtn: document.getElementById("rejectBtn"),
      previewPlayer: document.getElementById("previewPlayer"),
      previewSection: document.getElementById("previewSection"),
      audioInfo: document.getElementById("audioInfo"),
      status: document.getElementById("status"),
      loadingOverlay: document.getElementById("loadingOverlay"),
      fileName: document.getElementById("fileName"),
      fileDuration: document.getElementById("fileDuration"),
    }
  }

  bindEvents() {
    this.elements.uploadBtn.addEventListener("click", () => this.elements.audioFile.click())
    this.elements.audioFile.addEventListener("change", (e) => this.handleFileUpload(e))
    this.elements.recordBtn.addEventListener("click", () => this.startRecording())
    this.elements.stopBtn.addEventListener("click", () => this.stopRecording())
    this.elements.processBtn.addEventListener("click", () => this.processAudio())
    this.elements.downloadBtn.addEventListener("click", () => this.downloadAudio())
    this.elements.rejectBtn.addEventListener("click", () => this.rejectAudio())

    // Parameter controls
    ;["gain", "treble", "presence", "compression"].forEach((param) => {
      const control = document.getElementById(param + "Control")
      const display = document.getElementById(param + "Value")
      control.addEventListener("input", (e) => {
        display.textContent = Number.parseFloat(e.target.value).toFixed(1)
      })
    })
  }

  updateParameterDisplays() {
    ;["gain", "treble", "presence", "compression"].forEach((param) => {
      const control = document.getElementById(param + "Control")
      const display = document.getElementById(param + "Value")
      display.textContent = Number.parseFloat(control.value).toFixed(1)
    })
  }

  async startRecording() {
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true })
      this.mediaRecorder = new MediaRecorder(stream)
      this.recordedChunks = []

      this.mediaRecorder.ondataavailable = (event) => {
        if (event.data.size > 0) {
          this.recordedChunks.push(event.data)
        }
      }

      this.mediaRecorder.onstop = () => {
        const blob = new Blob(this.recordedChunks, { type: "audio/wav" })
        this.uploadRecordedAudio(blob)
        stream.getTracks().forEach((track) => track.stop())
      }

      this.mediaRecorder.start()
      this.isRecording = true
      this.elements.recordBtn.disabled = true
      this.elements.stopBtn.disabled = false
      this.showStatus("🎤 Recording... Click stop when finished", "info")
    } catch (error) {
      this.showStatus("❌ Could not access microphone", "error")
    }
  }

  stopRecording() {
    if (this.mediaRecorder && this.isRecording) {
      this.mediaRecorder.stop()
      this.isRecording = false
      this.elements.recordBtn.disabled = false
      this.elements.stopBtn.disabled = true
    }
  }

  async uploadRecordedAudio(blob) {
    const formData = new FormData()
    formData.append("audio", blob, "recorded_audio.wav")

    try {
      this.showStatus("Uploading recorded audio...", "info")
      const response = await fetch("/upload", {
        method: "POST",
        body: formData,
      })

      const result = await response.json()
      if (result.success) {
        this.handleUploadSuccess(result)
      } else {
        throw new Error(result.error)
      }
    } catch (error) {
      this.showStatus(`❌ Upload failed: ${error.message}`, "error")
    }
  }

  async handleFileUpload(event) {
    const file = event.target.files[0]
    if (!file) return

    const formData = new FormData()
    formData.append("audio", file)

    try {
      this.showStatus("Uploading file...", "info")
      const response = await fetch("/upload", {
        method: "POST",
        body: formData,
      })

      const result = await response.json()
      if (result.success) {
        this.handleUploadSuccess(result)
      } else {
        throw new Error(result.error)
      }
    } catch (error) {
      this.showStatus(`❌ Upload failed: ${error.message}`, "error")
    }
  }

  handleUploadSuccess(result) {
    this.currentFileId = result.file_id
    this.elements.fileName.textContent = result.filename
    this.elements.fileDuration.textContent = `${result.duration.toFixed(2)} seconds`
    this.elements.audioInfo.style.display = "block"
    this.elements.processBtn.disabled = false
    this.showStatus("✅ Audio uploaded successfully!", "success")
  }

  async processAudio() {
    if (!this.currentFileId) return

    const params = {
      gain: Number.parseFloat(document.getElementById("gainControl").value),
      treble: Number.parseFloat(document.getElementById("trebleControl").value),
      presence: Number.parseFloat(document.getElementById("presenceControl").value),
      compression: Number.parseFloat(document.getElementById("compressionControl").value),
    }

    try {
      this.elements.loadingOverlay.style.display = "flex"
      this.elements.processBtn.disabled = true

      const response = await fetch("/process", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          file_id: this.currentFileId,
          params: params,
        }),
      })

      const result = await response.json()
      if (result.success) {
        this.showPreview()
        this.showStatus("🎸 Transformation complete! Preview your audio", "success")
      } else {
        throw new Error(result.error)
      }
    } catch (error) {
      this.showStatus(`❌ Processing failed: ${error.message}`, "error")
      this.elements.processBtn.disabled = false
    } finally {
      this.elements.loadingOverlay.style.display = "none"
    }
  }

  showPreview() {
    const previewUrl = `/preview/${this.currentFileId}`
    this.elements.previewPlayer.src = previewUrl
    this.elements.previewSection.style.display = "block"
    this.elements.previewSection.scrollIntoView({ behavior: "smooth" })
  }

  async downloadAudio() {
    if (!this.currentFileId) return

    try {
      const response = await fetch(`/download/${this.currentFileId}`)
      if (!response.ok) throw new Error("Download failed")

      const blob = await response.blob()
      const url = URL.createObjectURL(blob)

      const a = document.createElement("a")
      a.href = url
      a.download = `electric_guitar_${new Date().getTime()}.wav`
      document.body.appendChild(a)
      a.click()

      URL.revokeObjectURL(url)
      document.body.removeChild(a)

      this.showStatus("💾 Audio saved successfully!", "success")
    } catch (error) {
      this.showStatus(`❌ Download failed: ${error.message}`, "error")
    }
  }

  rejectAudio() {
    this.elements.previewSection.style.display = "none"
    this.elements.processBtn.disabled = false
    this.showStatus("Audio rejected. Adjust settings and try again.", "info")
  }

  showStatus(message, type) {
    this.elements.status.textContent = message
    this.elements.status.className = `status ${type}`
    this.elements.status.style.display = "block"

    if (type === "info") {
      setTimeout(() => {
        this.elements.status.style.display = "none"
      }, 3000)
    }
  }
}

// Initialize the app when DOM is loaded
document.addEventListener("DOMContentLoaded", () => {
  new GuitarTransformer()
})
