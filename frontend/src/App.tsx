import { BrowserRouter, Navigate, Route, Routes, useParams } from "react-router-dom";
import { DatastoreQuarantineGate } from "@/components/DatastoreQuarantineDialog";
import { StepUpProvider } from "@/components/auth/StepUpProvider";
import { Layout } from "@/components/Layout";
import { SessionGate } from "@/components/SessionGate";
import { SettingsShell } from "@/components/SettingsShell";
import { SETTINGS_HOME } from "@/config/settingsNav";
import { About } from "@/pages/About";
import { Account } from "@/pages/settings/Account";
import { General } from "@/pages/settings/General";
import { AIConfig } from "@/pages/settings/AIConfig";
import { JobRadarSettings } from "@/pages/settings/JobRadar";
import { Audit } from "@/pages/settings/Audit";
import { Taxonomy } from "@/pages/settings/Taxonomy";
import { CompanyRules } from "@/pages/settings/CompanyRules";
import { ToolsConfig } from "@/pages/settings/ToolsConfig";
import { ConnectedClientsPage } from "@/components/settings/ConnectedClientsPage";
import { Personas } from "@/pages/settings/Personas";
import { PersonasAdmin } from "@/pages/settings/PersonasAdmin";
import { PersonaEditor } from "@/components/settings/personas/PersonaEditor";
import { Users } from "@/pages/settings/Users";
import { SchedulerSettings } from "@/pages/settings/SchedulerSettings";
import { Notifications } from "@/pages/settings/Notifications";
import { NotificationsInbox } from "@/pages/NotificationsInbox";
import { Storage } from "@/pages/settings/Storage";
import { Experience } from "@/features/profile/pages/Experience";
import { Education } from "@/features/profile/pages/Education";
import { CvStudio } from "@/features/cv/pages/CvStudio";
import { CvSynthLibrary } from "@/features/cv/pages/CvSynthLibrary";
import { CvBuilder } from "@/features/cv/pages/CvBuilder";
import { CvTemplateEditor } from "@/features/cv/pages/CvTemplateEditor";
import { Catalog } from "@/features/catalog/pages/Catalog";
import { CatalogGraph } from "@/features/catalog/components/catalog/CatalogGraph";
import { CatalogTree } from "@/features/catalog/components/catalog/CatalogTree";
import { Dashboard } from "@/features/profile/pages/Dashboard";
import { Applications } from "@/features/postings/pages/Applications";
import { OfferComparisonPage } from "@/features/postings/pages/OfferComparisonPage";
import { Contacts } from "@/features/contacts/pages/Contacts";
import { ApplicationKitPage } from "@/features/postings/pages/ApplicationKitPage";
import { ChatPage } from "@/features/chat/pages/ChatPage";
import { Generate } from "@/features/catalog/pages/Generate";
import { JobDetail } from "@/features/catalog/pages/JobDetail";
import { Onboarding } from "@/features/profile/pages/Onboarding";
import { OnboardingSetup } from "@/pages/OnboardingSetup";
import { ExpressOnboarding } from "@/features/profile/pages/ExpressOnboarding";
import { ExtensionSurfacePage } from "@/features/integrations/pages/ExtensionSurface";
import { SourceDetailPage } from "@/features/integrations/pages/SourceDetail";
import { Growth } from "@/features/growth/pages/Growth";
import { Interviews } from "@/features/interviews/pages/Interviews";
import { PathExplorer } from "@/features/paths/pages/PathExplorer";
import { ProfileEdit } from "@/features/profile/pages/ProfileEdit";
import { ProfileImport } from "@/features/profile/pages/ProfileImport";
import { Rankings } from "@/features/catalog/pages/Rankings";
import { Compare } from "@/features/catalog/pages/Compare";
import { PostingDetailPage } from "@/features/postings/pages/PostingDetailPage";
import { PostingKitPage } from "@/features/postings/pages/PostingKitPage";
import { CaptureHelpPage } from "@/features/postings/pages/CaptureHelpPage";
import { Explore } from "@/features/catalog/pages/Explore";
import { Autopilot } from "@/features/growth/pages/Autopilot";
import { AutopilotRunPage } from "@/features/growth/pages/AutopilotRunPage";
import { Assessment } from "@/features/assessment/pages/Assessment";
import { Universities } from "@/features/university/pages/Universities";
import { UniversityDetail } from "@/features/university/pages/UniversityDetail";
import { Companies } from "@/features/companies/pages/Companies";
import { MarketIntelligence } from "@/features/postings/pages/market-intelligence";
import { CompanyDetail } from "@/features/companies/pages/CompanyDetail";
import { SkillPage } from "@/features/skills/pages/SkillPage";
import { MarketGuide } from "@/features/career/pages/MarketGuide";

function UniversityRedirect() {
  const { id } = useParams();
  return <Navigate to={`/catalog/universities/${id}`} replace />;
}

export function App() {
  return (
    <BrowserRouter>
      <StepUpProvider>
        <DatastoreQuarantineGate />
        <Routes>
        <Route
          element={
            <SessionGate>
              <Layout />
            </SessionGate>
          }
        >
          <Route path="/" element={<Dashboard />} />
          <Route path="/chat" element={<ChatPage />} />
          <Route path="/onboarding" element={<Onboarding />} />
          <Route path="/onboarding/setup" element={<OnboardingSetup />} />
          <Route path="/onboarding/express" element={<ExpressOnboarding />} />
          <Route path="/catalog" element={<Catalog />}>
            <Route index element={<CatalogTree />} />
            <Route path="graph" element={<CatalogGraph />} />
            <Route path="generate" element={<Generate />} />
          </Route>
          <Route path="/jobs/:code" element={<JobDetail />} />
          <Route path="/generate" element={<Navigate to="/catalog/generate" replace />} />
          <Route path="/rankings" element={<Rankings />} />
          <Route path="/compare" element={<Compare />} />
          <Route path="/postings" element={<Explore />} />
          <Route path="/postings/search" element={<Navigate to="/postings" replace />} />
          <Route path="/postings/feed" element={<Navigate to="/postings" replace />} />
          <Route path="/postings/stats" element={<MarketIntelligence />} />
          <Route path="/postings/capture-help" element={<CaptureHelpPage />} />
          <Route path="/postings/:ref" element={<PostingDetailPage />} />
          <Route path="/postings/:ref/kit" element={<PostingKitPage />} />
          <Route path="/applications" element={<Applications />} />
          <Route path="/applications/offers" element={<OfferComparisonPage />} />
          <Route path="/contacts" element={<Contacts />} />
          <Route path="/applications/:id" element={<ApplicationKitPage />} />
          <Route path="/explore" element={<Navigate to="/postings" replace />} />
          <Route path="/radar" element={<JobRadarSettings />} />
          <Route path="/autopilot" element={<Autopilot />} />
          <Route path="/autopilot/runs/:runId" element={<AutopilotRunPage />} />
          <Route path="/interviews" element={<Interviews />} />
          <Route path="/growth" element={<Growth />} />
          <Route path="/paths" element={<PathExplorer />} />
          <Route path="/extensions/:extensionId" element={<ExtensionSurfacePage />} />
          <Route path="/sources/:sourceId" element={<SourceDetailPage />} />
          <Route path="/profile" element={<ProfileEdit />} />
          <Route path="/notifications" element={<NotificationsInbox />} />
          <Route path="/profile/import" element={<ProfileImport />} />
          <Route path="/profile/import/:documentId" element={<ProfileImport />} />
          <Route path="/profile/experience" element={<Experience />} />
          <Route path="/profile/education" element={<Education />} />
          <Route path="/profile/assessment" element={<Assessment />} />
          <Route path="/assessment" element={<Navigate to="/profile/assessment" replace />} />
          <Route path="/companies" element={<Companies />} />
          <Route path="/companies/:key" element={<CompanyDetail />} />
          <Route path="/skills/:key" element={<SkillPage />} />
          <Route path="/catalog/universities" element={<Universities />} />
          <Route path="/catalog/universities/:id" element={<UniversityDetail />} />
          <Route path="/universities" element={<Navigate to="/catalog/universities" replace />} />
          <Route path="/universities/:id" element={<UniversityRedirect />} />
          <Route path="/guides/market" element={<MarketGuide />} />
          <Route path="/cv" element={<CvStudio />} />
          <Route path="/cv/synth" element={<CvSynthLibrary />} />
          <Route path="/cv/:id" element={<CvBuilder />} />
          <Route path="/cv/templates/:id" element={<CvTemplateEditor />} />
          <Route path="/about" element={<About />} />
          <Route path="/settings" element={<SettingsShell />}>
            <Route index element={<Navigate to={SETTINGS_HOME} replace />} />
            <Route path="general" element={<General />} />
            <Route path="account" element={<Account />} />
            <Route path="radar" element={<Navigate to="/radar" replace />} />
            <Route path="ai" element={<AIConfig />} />
            <Route path="ai-admin" element={<AIConfig scope="system" />} />
            <Route path="tools" element={<ToolsConfig />} />
            <Route path="tools/connected-clients" element={<ConnectedClientsPage />} />
            <Route path="personas" element={<Personas />} />
            <Route path="personas/new" element={<PersonaEditor scope="user" />} />
            <Route path="personas/:id" element={<PersonaEditor scope="user" />} />
            <Route path="personas-admin" element={<PersonasAdmin />} />
            <Route path="personas-admin/new" element={<PersonaEditor scope="system" />} />
            <Route path="personas-admin/:id" element={<PersonaEditor scope="system" />} />
            <Route path="taxonomy" element={<Taxonomy />} />
            <Route path="companies" element={<CompanyRules />} />
            <Route path="users" element={<Users />} />
            <Route path="automations" element={<SchedulerSettings />} />
            {/* Legacy deep links (ADR-0033 INV-6): scheduler → automations */}
            <Route path="scheduler" element={<Navigate to="/settings/automations" replace />} />
            <Route path="notifications" element={<Notifications />} />
            <Route path="storage" element={<Storage />} />
            <Route path="audit" element={<Audit />} />
          </Route>
        </Route>
        </Routes>
      </StepUpProvider>
    </BrowserRouter>
  );
}
