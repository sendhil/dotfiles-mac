local config_dir = vim.fn.fnamemodify(debug.getinfo(1, "S").source:sub(2), ":p:h:h")

local function assert_equal(actual, expected, message)
	assert(
		vim.deep_equal(actual, expected),
		(message or "values differ") .. "\nexpected: " .. vim.inspect(expected) .. "\nactual: " .. vim.inspect(actual)
	)
end

local function test_quint_filetype_syntax_and_ftplugin()
	dofile(config_dir .. "/filetype.lua")
	local ft = vim.filetype.match({ filename = "spec.qnt" })
	assert_equal(ft, "quint", ".qnt files should resolve to the quint filetype")

	local buf = vim.api.nvim_create_buf(false, true)
	vim.api.nvim_buf_set_name(buf, "/tmp/quint_test_spec.qnt")
	vim.api.nvim_set_current_buf(buf)
	vim.cmd("filetype plugin on")
	vim.cmd("syntax on")
	vim.cmd("setfiletype quint")

	assert_equal(vim.bo[buf].filetype, "quint")
	assert_equal(vim.bo[buf].commentstring, "// %s")
	assert_equal(vim.b[buf].current_syntax, "quint")

	vim.api.nvim_buf_delete(buf, { force = true })
end

local function test_completion_configures_and_enables_quint_lsp()
	local specs = dofile(config_dir .. "/lua/plugins/completion.lua")
	local blink_spec
	for _, spec in ipairs(specs) do
		if spec[1] == "saghen/blink.cmp" then
			blink_spec = spec
			break
		end
	end
	assert(blink_spec and type(blink_spec.config) == "function", "blink.cmp spec should have a config function")

	local configured = {}
	local enabled_servers
	local fake_capabilities = { textDocument = { completion = { snippetSupport = true } } }

	local prev_blink = package.loaded["blink.cmp"]
	local prev_lsp_config = vim.lsp.config
	local prev_lsp_enable = vim.lsp.enable

	package.loaded["blink.cmp"] = {
		setup = function() end,
		get_lsp_capabilities = function(existing)
			return vim.tbl_deep_extend("force", {}, fake_capabilities, existing or {})
		end,
	}
	vim.lsp.config = function(server, cfg)
		configured[server] = cfg
	end
	vim.lsp.enable = function(servers)
		enabled_servers = servers
	end

	local ok, err = pcall(blink_spec.config, nil, blink_spec.opts)

	package.loaded["blink.cmp"] = prev_blink
	vim.lsp.config = prev_lsp_config
	vim.lsp.enable = prev_lsp_enable

	assert(ok, err)
	assert(configured.quint, "expected quint LSP server to be configured")
	assert_equal(configured.quint.cmd, { "quint-language-server", "--stdio" })
	assert_equal(configured.quint.filetypes, { "quint" })
	assert_equal(configured.quint.root_markers, { ".git" })
	assert_equal(configured.quint.capabilities, fake_capabilities)
	assert(vim.tbl_contains(enabled_servers, "quint"), "expected quint LSP server to be enabled")
end

test_quint_filetype_syntax_and_ftplugin()
test_completion_configures_and_enables_quint_lsp()

print("quint_lsp tests: ok")
