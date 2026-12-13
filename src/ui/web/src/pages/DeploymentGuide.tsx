import React, { useState } from 'react';
import {
  Box,
  Typography,
  Paper,
  Grid,
  Card,
  CardContent,
  Button,
  Chip,
  Divider,
  List,
  ListItem,
  ListItemIcon,
  ListItemText,
  Accordion,
  AccordionSummary,
  AccordionDetails,
  Link,
  Breadcrumbs,
  Stepper,
  Step,
  StepLabel,
  StepContent,
} from '@mui/material';
import {
  ExpandMore as ExpandMoreIcon,
  Code as CodeIcon,
  Architecture as ArchitectureIcon,
  Security as SecurityIcon,
  Speed as SpeedIcon,
  Storage as StorageIcon,
  BugReport as BugReportIcon,
  Rocket as RocketIcon,
  School as SchoolIcon,
  GitHub as GitHubIcon,
  Article as ArticleIcon,
  Build as BuildIcon,
  Api as ApiIcon,
  ArrowBack as ArrowBackIcon,
  CheckCircle as CheckCircleIcon,
} from '@mui/icons-material';
import { useNavigate } from 'react-router-dom';

const DeploymentGuide: React.FC = () => {
  const navigate = useNavigate();
  const [expandedSection, setExpandedSection] = useState<string | false>('overview');

  const handleChange = (panel: string) => (event: React.SyntheticEvent, isExpanded: boolean) => {
    setExpandedSection(isExpanded ? panel : false);
  };

  const deploymentMethods = [
    {
      name: "run.sh and run_frontend.sh",
      description: "One machine. run.sh creates a virtual environment, installs the Python dependencies, creates and seeds the local SQLite database on first run, and starts the API on port 8000. run_frontend.sh starts the console on port 3001.",
      pros: ["Two commands", "No Docker needed", "SQLite and ChromaDB run in-process"],
      cons: ["Single node only", "SQLite is not built for concurrent load"],
      commands: [
        "./run.sh",
        "./run_frontend.sh"
      ]
    },
  ];

  const deploymentSteps = [
    {
      label: "Prerequisites",
      description: "Install required software",
      content: [
        "Python 3.10 or newer, and Node 20 for the console",
        "No GPU needed: embeddings and ChromaDB run on CPU",
        "A Groq API key, or a local Ollama model"
      ]
    },
    {
      label: "Backend",
      description: "./run.sh",
      content: [
        "Creates .venv and installs the Python dependencies on the first run",
        "Creates .env from .env.example if there is none; put the key or the Ollama settings there",
        "Creates and seeds data/warehouse.db on the first run",
        "Starts the API on http://localhost:8000"
      ]
    },
    {
      label: "Console",
      description: "./run_frontend.sh",
      content: [
        "Installs the npm dependencies on the first run",
        "Starts the console on http://localhost:3001"
      ]
    },
    {
      label: "Health Checks",
      description: "Check that it is up",
      content: [
        "curl http://localhost:8000/api/v1/health",
        "Open http://localhost:8000/docs for the route list"
      ]
    }
  ];

  return (
    <Box sx={{ p: 3, maxWidth: 1200, mx: 'auto' }}>
      {/* Breadcrumbs */}
      <Breadcrumbs sx={{ mb: 2 }}>
        <Button startIcon={<ArrowBackIcon />} onClick={() => navigate('/documentation')}>
          Documentation
        </Button>
        <Typography color="text.primary">Deployment Guide</Typography>
      </Breadcrumbs>

      {/* Header */}
      <Box sx={{ mb: 4 }}>
        <Typography variant="h3" component="h1" gutterBottom sx={{ fontWeight: 'bold', color: 'primary.main' }}>
          Deployment Guide
        </Typography>
        <Typography variant="h5" component="h2" gutterBottom color="text.secondary">
          Running it on one machine
        </Typography>
        <Typography variant="body1" sx={{ mb: 2 }}>
          How to run the WarehouseOps AI on one machine, with the security settings to check first.
        </Typography>
        <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap', mb: 3 }}>
          <Chip label="One machine" color="primary" />
        </Box>
      </Box>

      {/* Deployment Methods */}
      <Accordion expanded={expandedSection === 'methods'} onChange={handleChange('methods')}>
        <AccordionSummary expandIcon={<ExpandMoreIcon />}>
          <Typography variant="h6" sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
            <BuildIcon color="primary" />
            Deployment Methods
          </Typography>
        </AccordionSummary>
        <AccordionDetails>
          <Grid container spacing={3}>
            {deploymentMethods.map((method, index) => (
              <Grid item xs={12} md={4} key={index}>
                <Card variant="outlined" sx={{ height: '100%' }}>
                  <CardContent>
                    <Typography variant="h6" gutterBottom>
                      {method.name}
                    </Typography>
                    <Typography variant="body2" color="text.secondary" sx={{ mb: 2 }}>
                      {method.description}
                    </Typography>
                    <Box sx={{ mb: 2 }}>
                      <Typography variant="subtitle2" gutterBottom>Pros:</Typography>
                      <List dense>
                        {method.pros.map((pro, proIndex) => (
                          <ListItem key={proIndex} sx={{ py: 0 }}>
                            <ListItemIcon>
                              <CheckCircleIcon fontSize="small" color="success" />
                            </ListItemIcon>
                            <ListItemText primary={pro} primaryTypographyProps={{ variant: 'body2' }} />
                          </ListItem>
                        ))}
                      </List>
                    </Box>
                    <Box sx={{ mb: 2 }}>
                      <Typography variant="subtitle2" gutterBottom>Commands:</Typography>
                      {method.commands.map((command, cmdIndex) => (
                        <Paper key={cmdIndex} sx={{ p: 1, bgcolor: 'grey.100', fontFamily: 'monospace', fontSize: '0.75rem', mb: 1 }}>
                          {command}
                        </Paper>
                      ))}
                    </Box>
                  </CardContent>
                </Card>
              </Grid>
            ))}
          </Grid>
        </AccordionDetails>
      </Accordion>

      {/* Deployment Steps */}
      <Accordion expanded={expandedSection === 'steps'} onChange={handleChange('steps')}>
        <AccordionSummary expandIcon={<ExpandMoreIcon />}>
          <Typography variant="h6" sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
            <RocketIcon color="primary" />
            Step-by-Step Deployment
          </Typography>
        </AccordionSummary>
        <AccordionDetails>
          <Stepper orientation="vertical">
            {deploymentSteps.map((step, index) => (
              <Step key={step.label} active={true}>
                <StepLabel>{step.label}</StepLabel>
                <StepContent>
                  <Typography variant="body2" color="text.secondary" sx={{ mb: 2 }}>
                    {step.description}
                  </Typography>
                  <List dense>
                    {step.content.map((item, itemIndex) => (
                      <ListItem key={itemIndex} sx={{ py: 0 }}>
                        <ListItemIcon>
                          <CheckCircleIcon fontSize="small" color="primary" />
                        </ListItemIcon>
                        <ListItemText primary={item} primaryTypographyProps={{ variant: 'body2' }} />
                      </ListItem>
                    ))}
                  </List>
                </StepContent>
              </Step>
            ))}
          </Stepper>
        </AccordionDetails>
      </Accordion>

      {/* Security Configuration */}
      <Accordion expanded={expandedSection === 'security'} onChange={handleChange('security')}>
        <AccordionSummary expandIcon={<ExpandMoreIcon />}>
          <Typography variant="h6" sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
            <SecurityIcon color="primary" />
            Security Configuration
          </Typography>
        </AccordionSummary>
        <AccordionDetails>
          <Grid container spacing={3}>
            <Grid item xs={12} md={6}>
              <Card variant="outlined">
                <CardContent>
                  <Typography variant="h6" gutterBottom>
                    🔐 Authentication
                  </Typography>
                  <List>
                    <ListItem>
                      <ListItemText 
                        primary="JWT Token Configuration" 
                        secondary="Set secure JWT secret and expiration times"
                      />
                    </ListItem>
                    <ListItem>
                      <ListItemText 
                        primary="Role-Based Access Control" 
                        secondary="Configure user roles and permissions"
                      />
                    </ListItem>
                    <ListItem>
                      <ListItemText 
                        primary="API Rate Limiting" 
                        secondary="Implement rate limiting for API endpoints"
                      />
                    </ListItem>
                  </List>
                </CardContent>
              </Card>
            </Grid>
            <Grid item xs={12} md={6}>
              <Card variant="outlined">
                <CardContent>
                  <Typography variant="h6" gutterBottom>
                    🛡️ Network Security
                  </Typography>
                  <List>
                    <ListItem>
                      <ListItemText 
                        primary="HTTPS Configuration" 
                        secondary="Enable SSL/TLS for all communications"
                      />
                    </ListItem>
                    <ListItem>
                      <ListItemText 
                        primary="Firewall Rules" 
                        secondary="Configure firewall rules for service access"
                      />
                    </ListItem>
                    <ListItem>
                      <ListItemText 
                        primary="Network Policies" 
                        secondary="Implement network policies and firewall rules"
                      />
                    </ListItem>
                    <ListItem>
                      <ListItemText 
                        primary="Secrets Management" 
                        secondary="Keep keys in .env, which git ignores; never commit them"
                      />
                    </ListItem>
                  </List>
                </CardContent>
              </Card>
            </Grid>
          </Grid>
        </AccordionDetails>
      </Accordion>

      {/* Troubleshooting */}
      <Accordion expanded={expandedSection === 'troubleshooting'} onChange={handleChange('troubleshooting')}>
        <AccordionSummary expandIcon={<ExpandMoreIcon />}>
          <Typography variant="h6" sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
            <BugReportIcon color="primary" />
            Troubleshooting
          </Typography>
        </AccordionSummary>
        <AccordionDetails>
          <Grid container spacing={3}>
            <Grid item xs={12} md={6}>
              <Card variant="outlined">
                <CardContent>
                  <Typography variant="h6" gutterBottom>
                    🚨 Common Issues
                  </Typography>
                  <List>
                    <ListItem>
                      <ListItemText 
                        primary="Database Connection Failed" 
                        secondary="Check that data/warehouse.db exists; ./run.sh creates it on the first run"
                      />
                    </ListItem>
                    <ListItem>
                      <ListItemText 
                        primary=" API Errors" 
                        secondary="Verify API keys and quota limits"
                      />
                    </ListItem>
                    <ListItem>
                      <ListItemText 
                        primary="MCP-style Tool Discovery Fails" 
                        secondary="Check adapter registration and tool definitions"
                      />
                    </ListItem>
                    <ListItem>
                      <ListItemText 
                        primary="Memory Issues" 
                        secondary="Increase container memory limits or optimize queries"
                      />
                    </ListItem>
                  </List>
                </CardContent>
              </Card>
            </Grid>
            <Grid item xs={12} md={6}>
              <Card variant="outlined">
                <CardContent>
                  <Typography variant="h6" gutterBottom>
                    🔧 Debug Commands
                  </Typography>
                  <List>
                    <ListItem>
                      <ListItemText 
                        primary="Check Service Status" 
                        secondary="lsof -iTCP:8000 -sTCP:LISTEN"
                      />
                    </ListItem>
                    <ListItem>
                      <ListItemText 
                        primary="View Logs" 
                        secondary="The terminal running ./run.sh prints the API log"
                      />
                    </ListItem>
                    <ListItem>
                      <ListItemText 
                        primary="Health Check" 
                        secondary="curl http://localhost:8000/api/v1/health"
                      />
                    </ListItem>
                    <ListItem>
                      <ListItemText 
                        primary="Database Check" 
                        secondary="sqlite3 data/warehouse.db '.tables'"
                      />
                    </ListItem>
                  </List>
                </CardContent>
              </Card>
            </Grid>
          </Grid>
        </AccordionDetails>
      </Accordion>

      {/* Footer */}
      <Box sx={{ mt: 4, pt: 3, borderTop: 1, borderColor: 'divider' }}>
        <Typography variant="body2" color="text.secondary" align="center">
          Deployment Guide - WarehouseOps AI
        </Typography>
        <Box sx={{ display: 'flex', justifyContent: 'center', gap: 2, mt: 2 }}>
          <Button 
            variant="outlined" 
            startIcon={<GitHubIcon />}
            href="https://github.com/Harshsoni-anlt/warehouseops-ai"
            target="_blank"
            rel="noopener noreferrer"
          >
            View Source
          </Button>
        </Box>
      </Box>
    </Box>
  );
};

export default DeploymentGuide;
