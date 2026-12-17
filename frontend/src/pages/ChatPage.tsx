import { useState, useEffect, useCallback, useRef } from 'react'
import { Sidebar } from '../components/Sidebar'
import { ChatInterface } from '../components/ChatInterface'
import { useAuth } from '../context/AuthContext'
import { useTheme } from '../context/ThemeContext'
import type { Conversation, ChatMessage } from '../types'
import { getConversations, getConversation, sendChatMessage, deleteConversation, uploadFile } from '../services/api'

interface PendingFile {
  file: File
  preview: string
  type: 'image' | 'pdf' | 'text'
  id: string
}

const LOCATION_TTL_MS = 5 * 60 * 1000

// Keywords that signal the user wants nearby care, emergency help, doctors, or pharmacies
const LOCATION_KEYWORDS = [
  'pharmacy', 'pharmacies', 'medical store', 'medical shop', 'chemist', 'drugstore',
  'hospital', 'hospitals', 'clinic', 'clinics', 'urgent care', 'emergency', 'ambulance',
  'nearest', 'nearby', 'near me', 'around me', 'closest', 'close to me',
  'in my area', 'near my location', 'find hospital', 'find clinic',
  'find pharmacy', 'find doctor', 'find a hospital', 'find a clinic',
  'find a pharmacy', 'find a doctor', 'which doctor', 'where to go',
  'doctor near', 'nearest doctor', 'nearby doctor',
]

function needsLocation(text: string): boolean {
  const lower = text.toLowerCase()
  return LOCATION_KEYWORDS.some((kw) => lower.includes(kw))
}

export function ChatPage() {
  const { user, logout } = useAuth()
  const { theme, setTheme, resolvedTheme } = useTheme()
  const [conversations, setConversations] = useState<Conversation[]>([])
  const [activeConversationId, setActiveConversationId] = useState<number | null>(null)
  const [messages, setMessages] = useState<ChatMessage[]>([])
  const [isLoading, setIsLoading] = useState(false)
  const [sidebarOpen, setSidebarOpen] = useState(true)
  const [pendingFiles, setPendingFiles] = useState<PendingFile[]>([])
  const lastMessageRef = useRef('')
  const cachedLocationRef = useRef<{ latitude: number; longitude: number; timestamp: number } | null>(null)

  useEffect(() => {
    loadConversations()
  }, [])

  const loadConversations = async () => {
    try {
      const data = await getConversations()
      setConversations(data)
    } catch (err) {
      console.error('Failed to load conversations:', err)
    }
  }

  const handleNewConversation = useCallback(async () => {
    setActiveConversationId(null)
    setMessages([])
  }, [])

  const handleSelectConversation = useCallback(async (id: number) => {
    try {
      const data = await getConversation(id)
      setMessages(data.messages.map((m: any, i: number) => ({
        id: i,
        role: m.role,
        content: m.content,
        created_at: m.created_at,
        sources: m.sources,
      })))
      setActiveConversationId(id)
    } catch (err) {
      console.error('Failed to load conversation:', err)
    }
  }, [])

  const handleDeleteConversation = useCallback(async (id: number) => {
    try {
      await deleteConversation(id)
      setConversations((prev) => prev.filter((c) => c.id !== id))
      if (activeConversationId === id) {
        setActiveConversationId(null)
        setMessages([])
      }
    } catch (err) {
      console.error('Failed to delete conversation:', err)
    }
  }, [activeConversationId])

  const handleUploadFile = useCallback((files: FileList) => {
    const filesToAdd: PendingFile[] = Array.from(files).map(file => ({
      file,
      preview: file.type.startsWith('image/') ? URL.createObjectURL(file) : '',
      type: file.type.startsWith('image/') ? 'image' : file.type === 'application/pdf' ? 'pdf' : 'text',
      id: `${Date.now()}-${Math.random()}`,
    }))
    setPendingFiles(prev => [...prev, ...filesToAdd])
  }, [])

  const handleRemoveFile = useCallback((fileId: string) => {
    setPendingFiles(prev => {
      const file = prev.find(f => f.id === fileId)
      if (file?.preview) URL.revokeObjectURL(file.preview)
      return prev.filter(f => f.id !== fileId)
    })
  }, [])

  const requestGeolocation = useCallback((): Promise<{ latitude: number; longitude: number } | null> => {
    const cached = cachedLocationRef.current
    if (cached && Date.now() - cached.timestamp < LOCATION_TTL_MS) {
      return Promise.resolve({ latitude: cached.latitude, longitude: cached.longitude })
    }
    return new Promise((resolve) => {
      if (!navigator.geolocation) {
        resolve(null)
        return
      }
      navigator.geolocation.getCurrentPosition(
        (pos) => {
          const coords = {
            latitude: pos.coords.latitude,
            longitude: pos.coords.longitude,
          }
          cachedLocationRef.current = { ...coords, timestamp: Date.now() }
          resolve(coords)
        },
        () => resolve(null),
        { timeout: 8000, maximumAge: LOCATION_TTL_MS },
      )
    })
  }, [])

  const handleSendMessage = useCallback(async (message: string) => {
    const filesToUpload = pendingFiles
    const hasFiles = filesToUpload.length > 0

    if (!message.trim() && !hasFiles) return

    // Remember the last text prompt so the error-card Retry button can resend it.
    if (message.trim()) {
      lastMessageRef.current = message
    }

    if (hasFiles) {
      setPendingFiles([])
    }

    const fileAttachments = hasFiles ? filesToUpload.map(pf => ({
      name: pf.file.name,
      url: pf.preview,
      type: pf.type as 'image' | 'pdf' | 'text',
    })) : undefined

    const userMsg: ChatMessage = {
      id: Date.now(),
      role: 'user',
      content: message || `Uploaded ${filesToUpload.length} file(s)`,
      created_at: new Date().toISOString(),
      files: fileAttachments,
    }
    setMessages((prev) => [...prev, userMsg])
    setIsLoading(true)

    try {
      const uploadedSources: string[] = []
      for (const pf of filesToUpload) {
        const result = await uploadFile(pf.file, pf.file.name)
        if (result?.source) {
          uploadedSources.push(result.source)
        }
      }

      // Request geolocation if the message has "near me" intent
      let latitude: number | undefined
      let longitude: number | undefined
      if (needsLocation(message)) {
        const coords = await requestGeolocation()
        if (coords) {
          latitude = coords.latitude
          longitude = coords.longitude
        }
      }

      const response = await sendChatMessage(
        message,
        activeConversationId ?? undefined,
        uploadedSources.length > 0 ? uploadedSources : undefined,
        latitude,
        longitude,
      )
      const assistantMsg: ChatMessage = {
        id: Date.now() + 1,
        role: 'assistant',
        content: response.reply,
        created_at: new Date().toISOString(),
        sources: response.sources ?? undefined,
        facility_data: response.facility_data,
      }
      setMessages((prev) => [...prev, assistantMsg])
      setActiveConversationId(response.conversation_id)
      await loadConversations()
    } catch (err: any) {
      const detail = err?.message || 'Sorry, I encountered an error. Please try again.'
      const errorMsg: ChatMessage = {
        id: Date.now() + 1,
        role: 'assistant',
        content: detail,
        created_at: new Date().toISOString(),
      }
      setMessages((prev) => [...prev, errorMsg])
    } finally {
      setIsLoading(false)
    }
  }, [activeConversationId, pendingFiles, requestGeolocation])

  const handleRetry = useCallback(() => {
    const last = lastMessageRef.current
    if (!last.trim() || isLoading) return
    handleSendMessage(last)
  }, [handleSendMessage, isLoading])

  return (
    <div className="h-screen flex overflow-hidden bg-bg">
      <Sidebar
        conversations={conversations}
        activeId={activeConversationId}
        onSelect={handleSelectConversation}
        onNewChat={handleNewConversation}
        onDelete={handleDeleteConversation}
        isOpen={sidebarOpen}
        onToggle={() => setSidebarOpen(!sidebarOpen)}
        theme={theme}
        setTheme={setTheme}
        user={user}
        onLogout={logout}
        resolvedTheme={resolvedTheme}
      />
      <ChatInterface
        messages={messages}
        isLoading={isLoading}
        onSend={handleSendMessage}
        onRetry={handleRetry}
        onToggleSidebar={() => setSidebarOpen(!sidebarOpen)}
        resolvedTheme={resolvedTheme}
        hasConversation={!!activeConversationId}
        sidebarOpen={sidebarOpen}
        onUploadFile={handleUploadFile}
        pendingFiles={pendingFiles}
        onRemoveFile={handleRemoveFile}
      />
    </div>
  )
}
