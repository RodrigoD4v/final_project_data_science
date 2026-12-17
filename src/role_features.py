import re
FAMILIES=[('engineering',r'engineer|developer|devops|software|programmer|data scien|data analy|architect|\bqa\b|tester|\bit\b|technical|scientist|machine learning|full.?stack|front.?end|back.?end|\bsre\b'),
 ('sales_marketing',r'sales|account exec|business develop|marketing|growth|\bseo\b|brand|partnership|revenue|\bsdr\b|\bbdr\b'),
 ('customer_support',r'support|customer success|customer service|customer care|helpdesk|service desk|client success|account manage'),
 ('finance_legal_hr',r'financ|account(ant|ing)|payroll|legal|counsel|compliance|\bhr\b|human resources|recruit|talent|people|bookkeep|audit|\btax\b'),
 ('operations_admin',r'operations|\bops\b|admin|assistant|coordinator|office|logistic|supply|procurement|secretary'),
 ('product_design',r'product|design|\bux\b|\bui\b|creative|content|writer|editor|copy'),
 ('consulting_analysis',r'consultant|specialist|analyst|advisor|adviser|strategist'),
 ('science_health',r'research|clinical|medical|scientist|laborator|technician|instructor|teacher|nurse|health'),
 ('management',r'manager|director|head of|\bvp\b|vice president|chief|\bc[eftmo]o\b|president|\blead\b|founder')]
SENIORITY=[('executive',r'director|head of|\bvp\b|vice president|chief|\bc[eftmo]o\b|president|founder'),
 ('manager_lead',r'manager|\blead\b|team lead|supervisor'),
 ('senior',r'senior|\bsr\b|principal|staff\b'),
 ('junior',r'junior|\bjr\b|intern|trainee|graduate|associate|assistant')]
def role_family(title):
    s=(title or '').lower() if isinstance(title,str) else ''
    if not s: return 'missing'
    for n,p in FAMILIES:
        if re.search(p,s): return n
    return 'other'
def seniority(title):
    s=title.lower() if isinstance(title,str) else ''
    if not s: return 'missing'
    for n,p in SENIORITY:
        if re.search(p,s): return n
    return 'standard'
