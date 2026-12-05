"""
Roadmap 28 R: starter templates (English). Starter text only: the company's lawyer reviews it before use.

Fields: {{name}} and the other filled-in values; {{signature:N}} is where signer N's signature goes.
There is no post-employment non-compete: it is void in India (Indian Contract Act s.27).
"""

# Filled from the person, the company and the date; the rest are typed in when the request is made
AUTO_FIELDS = {
    "name": "Name", "designation": "Designation", "department": "Department", "address": "Address",
    "email": "Email", "phone": "Phone", "employee_code": "Employee code", "joining_date": "Joining date",
    "company": "Company", "company_address": "Company address", "today": "Today's date", "number": "Request number",
}

_SIGN_BLOCK = """
<table style="width:100%;margin-top:28px"><tr>
<td style="width:50%;vertical-align:top">For {{company}}<br/>{{signature:2}}</td>
<td style="width:50%;vertical-align:top">{{name}}<br/>{{signature:1}}</td>
</tr></table>"""

STARTERS = {
    "nda_employee": {
        "name": "Non-disclosure agreement (employee)", "kind": "nda",
        "html": """
<h2 style="text-align:center">NON-DISCLOSURE AGREEMENT</h2>
<p>This agreement is made on {{today}} between <b>{{company}}</b>, {{company_address}} (the "Company"), and
<b>{{name}}</b>, {{designation}} (the "Employee").</p>
<p><b>1. Confidential information.</b> Everything the Employee learns about the Company's business that is not
public: designs, drawings, processes, formulas, prices, costs, customer and supplier lists, plans, software,
and the personal data of colleagues and customers.</p>
<p><b>2. What the Employee agrees.</b> To use confidential information only for their work; not to share it with
anyone outside the Company without written permission; to keep it safe; and to return or delete it when asked
or when leaving.</p>
<p><b>3. What is not covered.</b> Information that is public (not through the Employee), that the Employee knew
before, or that a court or authority orders to be disclosed (after telling the Company, where the law allows).</p>
<p><b>4. How long.</b> During employment and for {{years_after}} years after it ends; trade secrets for as long
as they stay secret.</p>
<p><b>5. Non-solicitation.</b> For {{months_after}} months after leaving, the Employee will not use confidential
information to approach the Company's customers or employees. (There is no restriction on working elsewhere
after leaving: such a restriction is void in India.)</p>
<p><b>6. Law.</b> The laws of {{governing_law}}; the courts at {{city}}.</p>""" + _SIGN_BLOCK,
    },
    "nda_mutual": {
        "name": "Mutual NDA (vendor / partner)", "kind": "nda",
        "html": """
<h2 style="text-align:center">MUTUAL NON-DISCLOSURE AGREEMENT</h2>
<p>This agreement is made on {{today}} between <b>{{company}}</b>, {{company_address}}, and <b>{{name}}</b>,
{{address}} (each a "Party").</p>
<p><b>1. Purpose.</b> The Parties will share confidential information to discuss or carry out: {{purpose}}.</p>
<p><b>2. Duties.</b> Each Party will use the other's confidential information only for the purpose, share it only
with its people who need it and are bound to keep it confidential, and protect it as it protects its own.</p>
<p><b>3. Exclusions.</b> Information that is public, already known, independently developed, or required by law
to be disclosed.</p>
<p><b>4. Term.</b> {{term_years}} years from the date above; the duties survive for {{years_after}} years after.</p>
<p><b>5. Return.</b> On request, each Party returns or destroys the other's information.</p>
<p><b>6. Law.</b> The laws of {{governing_law}}; the courts at {{city}}.</p>""" + _SIGN_BLOCK,
    },
    "fixed_term_contract": {
        "name": "Fixed-term employment contract", "kind": "contract",
        "html": """
<h2 style="text-align:center">FIXED-TERM EMPLOYMENT CONTRACT</h2>
<p>This contract is made on {{today}} between <b>{{company}}</b>, {{company_address}} (the "Employer"), and
<b>{{name}}</b>, {{address}} (the "Employee").</p>
<p><b>1. Job.</b> {{designation}}, at {{work_place}}.</p>
<p><b>2. Term.</b> From {{start_date}} to {{end_date}}. The contract ends on that date unless both agree in
writing to extend it.</p>
<p><b>3. Pay.</b> {{pay}}, paid monthly, less the deductions the law requires.</p>
<p><b>4. Hours and leave.</b> As per the site's shift roster and the Company's leave policy, and not less than
the law provides.</p>
<p><b>5. Ending early.</b> Either party may end this contract with {{notice_days}} days' written notice or pay
in lieu of notice.</p>
<p><b>6. Rules.</b> The Employee follows the Company's policies, including confidentiality and safety.</p>
<p><b>7. Law.</b> The laws of {{governing_law}}.</p>""" + _SIGN_BLOCK,
    },
    "service_agreement": {
        "name": "Service agreement (contractor / vendor)", "kind": "service_agreement",
        "html": """
<h2 style="text-align:center">SERVICE AGREEMENT</h2>
<p>This agreement is made on {{today}} between <b>{{company}}</b>, {{company_address}} (the "Client"), and
<b>{{name}}</b>, {{address}} (the "Service Provider").</p>
<p><b>1. Services.</b> {{scope}}</p>
<p><b>2. Term.</b> From {{start_date}} to {{end_date}}.</p>
<p><b>3. Fees.</b> {{fee}}, against the Service Provider's invoice, payable within {{payment_days}} days, less
tax deducted at source where the law requires it.</p>
<p><b>4. Independent contractor.</b> The Service Provider is not an employee. It is responsible for its own
people, their wages and statutory dues, and the taxes on its fees.</p>
<p><b>5. Confidentiality and work product.</b> The Service Provider keeps the Client's information confidential.
Work made for the Client under this agreement belongs to the Client once paid for.</p>
<p><b>6. Ending.</b> Either party may end this agreement with {{notice_days}} days' written notice; fees for work
done until then are paid.</p>
<p><b>7. Law.</b> The laws of {{governing_law}}; the courts at {{city}}.</p>""" + _SIGN_BLOCK,
    },
    "consultant_agreement": {
        "name": "Consultant agreement", "kind": "consultant_agreement",
        "html": """
<h2 style="text-align:center">CONSULTANCY AGREEMENT</h2>
<p>This agreement is made on {{today}} between <b>{{company}}</b>, {{company_address}} (the "Company"), and
<b>{{name}}</b>, {{address}} (the "Consultant").</p>
<p><b>1. Work.</b> The Consultant will advise on: {{scope}}.</p>
<p><b>2. Term.</b> From {{start_date}} to {{end_date}}.</p>
<p><b>3. Fees.</b> {{fee}}, against invoices, less tax deducted at source where the law requires it.</p>
<p><b>4. Status.</b> The Consultant is independent, not an employee, and may work for others if it does not
conflict with this work.</p>
<p><b>5. Confidentiality.</b> The Consultant keeps the Company's information confidential during and after this
agreement.</p>
<p><b>6. Ending.</b> Either party may end this agreement with {{notice_days}} days' written notice.</p>
<p><b>7. Law.</b> The laws of {{governing_law}}.</p>""" + _SIGN_BLOCK,
    },
    "addendum": {
        "name": "Addendum / amendment", "kind": "addendum",
        "html": """
<h2 style="text-align:center">ADDENDUM</h2>
<p>This addendum is made on {{today}} between <b>{{company}}</b> and <b>{{name}}</b>, and changes the
{{original_agreement}} between them.</p>
<p><b>1. The change.</b> {{change}}</p>
<p><b>2. From.</b> {{effective_date}}.</p>
<p><b>3. The rest.</b> Everything else in the original agreement stays the same.</p>""" + _SIGN_BLOCK,
    },
}

# Shown before sending: what this kind of signature does not cover
LEGAL_NOTES = [
    "An electronic signature with a one-time code, a drawn signature, the typed name and a sealed audit trail. "
    "In India, contracts made electronically are valid (IT Act 2000 s.10A) and the record is evidence "
    "(Bharatiya Sakshya Adhiniyam 2023 s.63). Only Aadhaar eSign or a DSC is presumed by law (IT Act s.3A).",
    "Not for: negotiable instruments other than cheques, powers of attorney, trusts, wills, or contracts to sell or "
    "convey immovable property (IT Act First Schedule).",
    "E-signing does not pay stamp duty: add the e-stamp certificate where the agreement needs one.",
    "UAE (Decree-Law 46/2021) and KSA (Electronic Transactions Law) accept electronic signatures for ordinary "
    "commercial contracts; some documents need a notary.",
    "Starter templates are a starting point: have your lawyer review them.",
]
