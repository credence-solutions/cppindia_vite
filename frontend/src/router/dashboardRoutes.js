// Staff dashboard routes (/dashboard/...). Kept out of router/index.js so
// scripts/spa-routes.js never turns them into static pages. Everything is a
// lazy import so public visitors never download the dashboard chunk.
export default [
  {
    path: '/dashboard',
    component: () => import('@/components/dashboard/DashboardLayout.vue'),
    meta: { robots: 'noindex' },
    children: [
      {
        path: '',
        name: 'DashboardHome',
        component: () => import('@/views/Dashboard/DashboardHomeView.vue'),
        meta: { requiresStaff: true, title: 'Dashboard | CppIndia' },
      },
      {
        path: 'login',
        name: 'DashboardLogin',
        component: () => import('@/views/Dashboard/LoginView.vue'),
        meta: { public: true, title: 'Staff login | CppIndia' },
      },
      {
        path: 'accept-invite',
        name: 'DashboardAcceptInvite',
        component: () => import('@/views/Dashboard/AcceptInviteView.vue'),
        meta: { public: true, title: 'Accept invite | CppIndia' },
      },
      {
        path: 'reset-password',
        name: 'DashboardResetPassword',
        component: () => import('@/views/Dashboard/ResetPasswordView.vue'),
        meta: { public: true, title: 'Reset password | CppIndia' },
      },
      {
        path: 'proposals',
        name: 'DashboardProposals',
        component: () => import('@/views/Dashboard/ProposalsView.vue'),
        meta: { requiresStaff: true, permission: 'proposal.view', title: 'Proposals | CppIndia' },
      },
      {
        path: 'proposals/:id',
        name: 'DashboardProposalDetail',
        component: () => import('@/views/Dashboard/ProposalDetailView.vue'),
        meta: { requiresStaff: true, permission: 'proposal.view', title: 'Proposal | CppIndia' },
      },
      {
        path: 'cfp',
        name: 'DashboardCfpCalls',
        component: () => import('@/views/Dashboard/CfpCallsView.vue'),
        meta: { requiresStaff: true, permission: 'cfp.manage', title: 'CFP calls | CppIndia' },
      },
    ],
  },
]
