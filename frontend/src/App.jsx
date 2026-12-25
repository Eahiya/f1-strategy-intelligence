import React from 'react';
import { BrowserRouter as Router, Routes, Route, Navigate } from 'react-router-dom';
import ErrorBoundary from './components/ErrorBoundary';
import './v2/v2.css';
import AppShell from './v2/components/AppShell';
import StrategyLab from './v2/pages/StrategyLab';
import TireModel from './v2/pages/TireModel';
import RaceReplay from './v2/pages/RaceReplay';
import ModelReport from './v2/pages/ModelReport';
import Pace from './v2/pages/Pace';

const page = (Component) => (
  <AppShell>
    <Component />
  </AppShell>
);

const App = () => (
  <ErrorBoundary>
    <Router>
      <Routes>
        <Route path="/" element={<Navigate to="/lab" replace />} />
        <Route path="/lab" element={page(StrategyLab)} />
        <Route path="/tires" element={page(TireModel)} />
        <Route path="/replay" element={page(RaceReplay)} />
        <Route path="/pace" element={page(Pace)} />
        <Route path="/report" element={page(ModelReport)} />
        <Route path="*" element={<Navigate to="/lab" replace />} />
      </Routes>
    </Router>
  </ErrorBoundary>
);

export default App;
