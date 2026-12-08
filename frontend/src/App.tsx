import { useCallback, useEffect, useState } from 'react'
import { Navigate, Route, Routes } from 'react-router-dom'
import { api, type AppConfig } from './api'
import Layout from './components/Layout'
import Architecture from './pages/Architecture'
import Chat from './pages/Chat'
import Insights from './pages/Insights'
import Library from './pages/Library'

export default function App() {
  const [config, setConfig] = useState<AppConfig | null>(null)
  const [openHandoffs, setOpenHandoffs] = useState(0)

  const refresh = useCallback(() => {
    api.config().then(setConfig).catch(() => setConfig(null))
    api.insights().then((i) => setOpenHandoffs(i.handoffs_open)).catch(() => {})
  }, [])

  useEffect(() => { refresh() }, [refresh])

  return (
    <Layout config={config} openHandoffs={openHandoffs}>
      <Routes>
        <Route path="/" element={<Chat config={config} onChange={refresh} />} />
        <Route path="/c/:conversationId" element={<Chat config={config} onChange={refresh} />} />
        <Route path="/library" element={<Library onChange={refresh} />} />
        <Route path="/insights" element={<Insights onChange={refresh} />} />
        <Route path="/architecture" element={<Architecture config={config} />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </Layout>
  )
}
