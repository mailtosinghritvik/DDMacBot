# DDMac Proposal Template Setup

## Template File Requirements

Create a Word document (.docx) with the following placeholders:

### Client Information
- `TO_PLACE_HOLDER` - Client company name
- `ATTN_PLACE_HOLDER` - Client contact person

### Project Details
- `PROJECT_PLACE_HOLDER` - Project name/description
- `DATE_PLACE_HOLDER` - Proposal date

### Project Basis
- `BASIS_1_PLACE_HOLDER` - First basis point
- `BASIS_2_PLACE_HOLDER` - Second basis point  
- `BASIS_3_PLACE_HOLDER` - Third basis point

### Cost Information
- `COSTNAME_1_PLACE_HOLDER` - First cost item name
- `COSTVALUE_1_PLACE_HOLDER` - First cost item value
- `COSTNAME_2_PLACE_HOLDER` - Second cost item name
- `COSTVALUE_2_PLACE_HOLDER` - Second cost item value
- `COSTTOTAL_PLACE_HOLDER` - Total project cost

### Exclusions
- `NOT_INCLUDED_1_PLACE_HOLDER` - First exclusion
- `NOT_INCLUDED_2_PLACE_HOLDER` - Second exclusion
- `NOT_INCLUDED_3_PLACE_HOLDER` - Third exclusion

### Qualifications
- `QUALIFICATIONS_1` - First qualification
- `QUALIFICATIONS_2` - Second qualification

## Setup Instructions

1. Create your Word template with the above placeholders
2. Save it as a .docx file
3. Update the `TEMPLATE_PATH` variable in Chat.py to point to your template
4. Example: `TEMPLATE_PATH = "/Users/ritviksingh/Desktop/Ace148/DDMacBot/ddmac_template.docx"`

## How It Works

1. User discusses project in chat
2. AI extracts information from conversation
3. AI searches vector store for similar proposals
4. AI returns structured dictionary with values
5. Template placeholders are replaced with extracted values
6. User downloads completed proposal

The AI will intelligently fill in placeholders based on:
- Direct information from conversation
- Similar data from uploaded proposals
- Industry-standard defaults for electrical/construction projects
