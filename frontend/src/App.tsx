import { Route, Routes } from 'react-router-dom';
import { Layout } from './components/Layout';
import { CreateModelWizard } from './pages/CreateModelWizard';
import { Dashboard } from './pages/Dashboard';
import { ModelDetail } from './pages/ModelDetail';

export default function App() {
  return (
    <Layout>
      <Routes>
        <Route path="/" element={<Dashboard />} />
        <Route path="/new" element={<CreateModelWizard />} />
        <Route path="/models/:id" element={<ModelDetail />} />
      </Routes>
    </Layout>
  );
}
