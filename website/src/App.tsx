import { useState } from "react";
import { BrowserRouter, Route, Routes } from "react-router-dom";
import { Layout } from "./components/Layout";
import { OverviewPage } from "./pages/OverviewPage";
import { SimulatorPage } from "./pages/SimulatorPage";
import { BenchmarksPage } from "./pages/BenchmarksPage";
import { HardwarePage } from "./pages/HardwarePage";
import { EvidencePage } from "./pages/EvidencePage";
import { NotFoundPage } from "./pages/NotFoundPage";

export default function App() {
  const [modalOpen, setModalOpen] = useState(false);
  const [announcement, setAnnouncement] = useState("");

  return (
    <BrowserRouter basename={import.meta.env.BASE_URL}>
      <Layout modalOpen={modalOpen} announcement={announcement}>
        <Routes>
          <Route path="/" element={<OverviewPage />} />
          <Route
            path="/simulator"
            element={<SimulatorPage onAnnounce={setAnnouncement} />}
          />
          <Route
            path="/benchmarks"
            element={<BenchmarksPage onModalStateChange={setModalOpen} />}
          />
          <Route path="/hardware" element={<HardwarePage />} />
          <Route path="/evidence" element={<EvidencePage />} />
          <Route path="*" element={<NotFoundPage />} />
        </Routes>
      </Layout>
    </BrowserRouter>
  );
}
