# C++ Documentation System for Developer and AI Onboarding

## Why
- **AI Agent Efficiency**: Enable AI agents to work effectively with the codebase by providing both high-level context and detailed documentation with high information density (avoiding context window bloat)
- **Developer Onboarding**: Make it easier for new developers to understand the project structure, module purposes, and code details
- **Capture Design Intent**: Document design constraints, architectural decisions, and implementation considerations that aren't obvious from code alone
- **Maintainability**: Provide a clear documentation structure that both humans and AI agents can navigate and maintain consistently

## What

### 1. Module-Level Documentation (.md files)
For each module in `src/` (each .h/.cpp pair or standalone source file), create a `.md` file placed alongside the source with these sections:
- **Purpose**: What the module does overall
- **Public**: High-level contextual information for consumers of the module
- **Internal**: High-level contextual information for developers modifying the module

### 2. In-Source Detailed Documentation
Plain `//` comments placed at definitions throughout the source code:

**Functions** - labeled sections:
```cpp
// Purpose: <what the function does>
// Public: <usage context for callers>
// Internal: <implementation notes for maintainers>
```

**Types, fields, and global variables** - purpose only, no section labels:
```cpp
// <description of purpose>
```

### 3. AI Agent Guide (CLAUDE.md)
A `CLAUDE.md` file in the `src/` directory providing a compact reference for AI agents on:
- How documentation is structured
- How to navigate the documentation
- How to maintain documentation consistency

### Quality Standards
- High information density - concise and essential, not wordy
- Meaningful content throughout - no placeholders or TODOs
- Focused on context and understanding, not redundant with code

## Success Criteria
- [ ] Every module in `src/` (each .h/.cpp pair or standalone .h or .cpp file) has a corresponding `.md` file
- [ ] Each `.md` file contains all three sections: Purpose, Public, and Internal
- [ ] All sections contain meaningful, substantive content (no placeholders or TODO markers)
- [ ] Documentation focuses on high-level context rather than individual function/type API documentation
- [ ] Content quality is sufficient for an AI agent to understand module boundaries, usage patterns, and modification guidelines
- [ ] In-source documentation added to all function definitions with labeled Purpose, Public, and Internal sections
- [ ] In-source documentation added to all type definitions with purpose descriptions
- [ ] In-source documentation added to all global variables with purpose descriptions
- [ ] A CLAUDE.md file exists in `src/` documenting the documentation structure for AI agents
- [ ] All documentation maintains high information density without unnecessary wordiness
