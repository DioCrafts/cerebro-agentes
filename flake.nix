{
  description = "cerebro-agentes: entorno de desarrollo";

  nixConfig = {
    extra-substituters = ["https://nix-community.cachix.org"];
    extra-trusted-public-keys = ["nix-community.cachix.org-1:mB9FSh9qf2dCimDSUo8Zy7bkq5CX+/rkCWyvRCYg3Fs="];
  };

  inputs = {
    # packages
    nixpkgs.url = "github:nixos/nixpkgs/nixos-26.05";
    nixpkgs-unstable.url = "github:nixos/nixpkgs/nixpkgs-unstable";

    # flake-parts
    flake-parts = {
      url = "github:hercules-ci/flake-parts";
      inputs.nixpkgs-lib.follows = "nixpkgs";
    };
    flake-root.url = "github:srid/flake-root";
    systems.url = "github:nix-systems/default";
    process-compose-flake.url = "github:Platonic-Systems/process-compose-flake";
    services-flake.url = "github:juspay/services-flake";

    # utils
    devshell = {
      url = "github:numtide/devshell";
      inputs.nixpkgs.follows = "nixpkgs";
    };
    treefmt-nix = {
      url = "github:numtide/treefmt-nix";
      inputs.nixpkgs.follows = "nixpkgs";
    };
    flake-compat = {
      url = "github:nix-community/flake-compat";
      flake = false;
    };
    devour-flake = {
      url = "github:srid/devour-flake";
      flake = false;
    };
    haumea = {
      url = "github:nix-community/haumea/v0.2.2";
      inputs.nixpkgs.follows = "nixpkgs";
    };
    lib-extras = {
      url = "github:aldoborrero/lib-extras";
      inputs.nixpkgs.follows = "nixpkgs";
    };
  };

  outputs = inputs @ {
    flake-parts,
    haumea,
    nixpkgs,
    nixpkgs-unstable,
    ...
  }: let
    lib = nixpkgs-unstable.lib.extend (l: _: (inputs.lib-extras.lib l));
    localInputs = haumea.lib.load {
      src = ./.;
      loader = haumea.lib.loaders.path;
    };
  in
    flake-parts.lib.mkFlake {
      inherit inputs;
      specialArgs = {inherit lib localInputs;};
    }
    {
      imports = [
        inputs.flake-root.flakeModule
        inputs.treefmt-nix.flakeModule
        inputs.devshell.flakeModule
      ];
      systems = ["x86_64-linux" "aarch64-linux" "aarch64-darwin"];
      perSystem = {
        pkgs,
        pkgsUnstable,
        system,
        config,
        ...
      }: {
        # nixpkgs
        _module.args = {
          pkgs = lib.nix.mkNixpkgs {
            inherit system;
            inherit (inputs) nixpkgs;
          };
          pkgsUnstable = lib.nix.mkNixpkgs {
            inherit system;
            nixpkgs = inputs.nixpkgs-unstable;
          };
        };

        # shell
        devshells.default = {
          name = "cerebro-agentes";
          packages =
            (with pkgsUnstable; [
              httpie
              onnxruntime
              playwright
              uv
              nodejs_24
              poppler
              python314
              stdenv
            ])
            ++ lib.optionals pkgsUnstable.stdenv.isLinux [
              pkgsUnstable.bubblewrap
            ];
          commands = with lib;
          with builtins; let
            uvCommand = {
              bin,
              args ? ["$@"],
            }: {
              category = "python";
              name = "${bin}";
              help = "Run ${bin}";
              command = "uv run ${bin} ${concatStringsSep " " args}";
            };
            commandList = [
              {bin = "pytest";}
            ];
          in
            (map uvCommand commandList)
            ++ [
              {
                category = "Tools";
                name = "fmt";
                help = "Format the source tree";
                command = "nix fmt";
              }
              {
                category = "Tools";
                name = "check";
                help = "Checks the source tree";
                command = "nix flake check";
              }
            ];
          env = with lib; [
            {
              name = "LD_LIBRARY_PATH";
              value = "${makeLibraryPath (with pkgsUnstable; [
                stdenv.cc.cc.lib
              ])}";
            }
            {
              name = "PLAYWRIGHT_BROWSERS_PATH";
              value = pkgsUnstable.playwright-driver.browsers-chromium;
            }
            {
              name = "PLAYWRIGHT_NODEJS_PATH";
              value = getExe pkgsUnstable.nodejs_24;
            }
          ];
        };

        # checks
        checks = with lib;
        # merge in the package derivations to force a build of all packages during a `nix flake check`
          mapAttrs' (n: nameValuePair "package-${n}") self'.packages;

        # formatter
        treefmt.config = {
          inherit (config.flake-root) projectRootFile;
          flakeFormatter = true;
          flakeCheck = true;
          programs = {
            alejandra.enable = true;
            ruff-format.enable = true;
            deadnix.enable = true;
            mdformat.enable = true;
            prettier.enable = true;
            ruff-check.enable = true;
          };
          settings.formatter = {
            prettier.excludes = [
              "*.md"
              "./tests/*"
              "*.html"
            ];
            ruff-check.options = ["--fix"];
          };
        };
      };
    };
}
